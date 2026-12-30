#!/usr/bin/env python3
"""Runs ON the Raspberry Pi (not on the OctoPrint venv, plain system
python3 — stdlib only). Polls OctoPrint locally every few seconds and
keeps 3d.vsoller.com.br's live print status (progress + nozzle/bed temps)
in sync on its own, independent of any Claude session.

Contract with the rest of the pipeline (see project_vsoller_3d_platform.md
/ reference_vsoller_3d_api.md in Claude's memory):
- If a print entry with status "printing" already exists on the site
  (created ahead of time via scripts/update_print.py, with a nice title/
  STL/description), this agent ADOPTS it and just keeps progress+temps
  fresh.
- If no such entry exists when a print starts (e.g. started straight from
  OctoPrint's own UI, bypassing the usual flow), the agent creates a bare
  one from the gcode filename so nothing goes untracked.
- On completion/cancel/failure, the agent closes the entry out (status +
  duration + finishedAt) and goes back to idle.

Runs forever; install via a `pi` user crontab (@reboot + a keepalive
check), not systemd, since this account has no passwordless sudo. See
`scripts/pi_agent_install.sh`.
"""

import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request

# Secrets are NEVER hardcoded here (this file is committed to a *public*
# repo) — they're loaded from ~/.vsoller3d_agent.env on the Pi at runtime,
# a file that never leaves the Pi and is chmod 600. See
# pi_agent_install.sh / README for how that file gets created.
def _load_env_file(path):
    values = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    return values


_ENV_FILE = os.path.expanduser("~/.vsoller3d_agent.env")
_env = {**_load_env_file(_ENV_FILE), **os.environ}

OCTOPRINT_BASE = "http://localhost"
OCTOPRINT_API_KEY = _env.get("OCTOPRINT_API_KEY")
SITE_API_BASE = _env.get("VSOLLER_3D_API_BASE", "https://api.3d.vsoller.com.br")
SITE_API_KEY = _env.get("VSOLLER_3D_API_KEY")

if not OCTOPRINT_API_KEY or not SITE_API_KEY:
    sys.exit(
        f"Missing OCTOPRINT_API_KEY / VSOLLER_3D_API_KEY. "
        f"Create {_ENV_FILE} (chmod 600) with both, see pi_agent_install.sh."
    )

STATE_FILE = os.path.expanduser("~/.vsoller3d_agent_state.json")
POLL_INTERVAL = 5  # seconds
PHOTO_INTERVAL = 60  # seconds between webcam snapshots while printing
NIGHT_PHOTO_INTERVAL = 5 * 60  # each one lights the lamp for 60 s, and Vitor does not want it on all the time
PHOTO_NOW = os.path.expanduser("~/print_queue/photo-now")  # left by print_queue.py when Claude asks for the light
LIGHT_WEBHOOK = _env.get("HA_WEBHOOK_LIGHT")  # same lamp print_queue.py uses, it goes off by itself
DARK = 20000  # bytes, same limit as print_queue.py: a smaller snapshot was taken in the dark
NIGHT = (18, 6)  # Brasília time, from/to hour: photos need the lamp


def log(msg):
    # stdout is already redirected into LOG_FILE by the cron/nohup wrapper —
    # just print, don't also append here (that duplicated every line).
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def octoprint_get(path):
    req = urllib.request.Request(f"{OCTOPRINT_BASE}{path}")
    req.add_header("X-Api-Key", OCTOPRINT_API_KEY)
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read())


def octoprint_get_binary(path):
    req = urllib.request.Request(f"{OCTOPRINT_BASE}{path}")
    req.add_header("X-Api-Key", OCTOPRINT_API_KEY)
    with urllib.request.urlopen(req, timeout=8) as resp:
        return resp.read()


def octoprint_post(path, payload):
    req = urllib.request.Request(
        f"{OCTOPRINT_BASE}{path}",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
    )
    req.add_header("X-Api-Key", OCTOPRINT_API_KEY)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=8):
        pass


def ensure_connected():
    """This printer's OctoPrint has autoconnect=false (confirmed) — after
    any OctoPrint restart (e.g. the Pi rebooting), the serial connection
    to the printer has to be re-established manually or it just sits
    disconnected forever. Do that automatically here so a Pi reboot
    doesn't permanently strand the printer."""
    try:
        conn = octoprint_get("/api/connection")
        if conn.get("current", {}).get("state") in ("Closed", "Error", "Offline", None):
            log("printer not connected — attempting to reconnect")
            octoprint_post("/api/connection", {"command": "connect", "port": "/dev/ttyUSB0", "baudrate": 115200})
    except Exception:
        log("ensure_connected failed:")
        log(traceback.format_exc())


def site_request(method, path, payload=None):
    url = f"{SITE_API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    req.add_header("x-api-key", SITE_API_KEY)
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = resp.read()
        return json.loads(body) if body else None


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {"site_id": None, "job_name": None, "last_photo": 0}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


def clean_title(filename):
    # Arc Welder (and possibly other post-processors) postfix the gcode
    # filename with e.g. ".aw" before the extension — strip that too so an
    # auto-created title doesn't read "Foo.Aw".
    name = re.sub(r"(\.aw)?\.gco(de)?$", "", filename or "Impressao", flags=re.IGNORECASE)
    name = name.replace("_", " ").replace("-", " ").strip()
    return name.title() or "Impressao"


def material_of(filename):
    name = (filename or "").lower()
    return "PETG" if "petg" in name else "PLA" if "pla" in name else ""


def filament_grams(job, filename):
    """Weight from OctoPrint's gcode analysis (1.75mm filament). None when the file wasn't analysed."""
    length_mm = (((job.get("job") or {}).get("filament") or {}).get("tool0") or {}).get("length")
    if not length_mm:
        return None
    density = 1.27 if material_of(filename) == "PETG" else 1.24  # g/cm3
    return round(length_mm * 3.14159 * 0.875**2 / 1000 * density, 1)


def find_existing_printing_entry():
    # Adopt a "printing" entry if one exists — but also fall back to a
    # freshly-created "queued" one (created in the last 5 minutes). There's
    # an inherent race between "tell OctoPrint to print" and "flip the site
    # entry to printing" in the usual pre-create-then-start flow; without
    # this fallback a lucky-timed tick creates a bare duplicate entry
    # instead of adopting the nicely-titled one that was about to be ready
    # (hit this for real 2026-08-17, see project_vsoller_3d_platform.md).
    try:
        items = site_request("GET", "/prints")["items"]
    except Exception:
        return None
    now = time.time()
    candidates = [
        i
        for i in items
        if i.get("status") == "printing" or (i.get("status") == "queued" and now - i.get("createdAt", 0) < 300)
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda i: i.get("updatedAt", 0), reverse=True)
    return candidates[0]["id"]


def is_night(now=None):
    hour = time.gmtime((now or time.time()) - 3 * 3600).tm_hour  # Brasília is UTC-3 all year
    return hour >= NIGHT[0] or hour < NIGHT[1]


def photo_due(last, now):
    if os.path.isfile(PHOTO_NOW):
        os.remove(PHOTO_NOW)
        return True
    return now - last >= (NIGHT_PHOTO_INTERVAL if is_night(now) else PHOTO_INTERVAL)


def light_for_photo():
    """A dark photo is better than none: a lamp failure never stops the snapshot."""
    if not LIGHT_WEBHOOK or not is_night():
        return
    try:
        with urllib.request.urlopen(urllib.request.Request(LIGHT_WEBHOOK, data=b"", method="POST"), timeout=8):
            pass
        time.sleep(6)  # lamp on + camera exposure
    except Exception as exc:
        log(f"light failed: {type(exc).__name__}")


def upload_photo(site_id):
    light_for_photo()  # every photo, not only the first: the lamp goes off by itself after a while
    img = octoprint_get_binary("/webcam/?action=snapshot")
    if len(img) < DARK and is_night():  # Home Assistant turns the lamp off after 60 s and ignores
        # requests until then, so it may have gone off right after this one: now a new request works
        light_for_photo()
        img = octoprint_get_binary("/webcam/?action=snapshot")
        if len(img) < DARK:
            log("photo still dark with the lamp requested twice")
    created = site_request(
        "POST",
        f"/prints/{site_id}/upload-url",
        {"kind": "photo", "filename": "live.jpg", "contentType": "image/jpeg"},
    )
    put_req = urllib.request.Request(created["uploadUrl"], data=img, method="PUT")
    put_req.add_header("Content-Type", "image/jpeg")
    with urllib.request.urlopen(put_req, timeout=15):
        pass
    current = site_request("GET", f"/prints/{site_id}")
    photos = (current.get("photos") or []) + [created["key"]]
    site_request("PATCH", f"/prints/{site_id}", {"photos": photos})


UPLOADS_DIR = os.path.expanduser("~/.octoprint/uploads")
MODEL_EXTS = (".stl", ".STL", ".3mf")
MISSING_TAG = "sem-modelo"


def model_path(job_name):
    """Every print must have its 3D model on the site. The model travels to the
    Pi as a sidecar next to the gcode in OctoPrint's uploads, same basename:
    Foo_PLA.gcode (or Foo_PLA.aw.gcode) -> Foo_PLA.stl / .3mf."""
    base = re.sub(r"(\.aw)?\.gco(de)?$", "", job_name or "", flags=re.IGNORECASE)
    for ext in MODEL_EXTS:
        path = os.path.join(UPLOADS_DIR, base + ext)
        if base and os.path.isfile(path):
            return path
    return None


def ensure_model(site_id, job_name):
    """Attach the sidecar model as stlKey. Returns True once the entry has one.
    Without a sidecar, tags the entry `sem-modelo` so the gap is visible and
    keeps retrying every tick (the sidecar may land after the print starts)."""
    try:
        entry = site_request("GET", f"/prints/{site_id}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # hidden entries aren't readable via the public route: nothing to show, skip
            return True
        raise
    tags = entry.get("tags") or []
    if entry.get("stlKey"):
        if MISSING_TAG in tags:
            site_request("PATCH", f"/prints/{site_id}", {"tags": [t for t in tags if t != MISSING_TAG]})
        return True
    path = model_path(job_name)
    if not path:
        if MISSING_TAG not in tags:
            site_request("PATCH", f"/prints/{site_id}", {"tags": tags + [MISSING_TAG]})
            log(f"NO MODEL for {job_name}: put {os.path.splitext(job_name)[0]}.stl in {UPLOADS_DIR}")
        return False
    created = site_request(
        "POST",
        f"/prints/{site_id}/upload-url",
        {"kind": "stl", "filename": os.path.basename(path), "contentType": "model/stl"},
    )
    with open(path, "rb") as f:
        put_req = urllib.request.Request(created["uploadUrl"], data=f.read(), method="PUT")
    put_req.add_header("Content-Type", "model/stl")
    with urllib.request.urlopen(put_req, timeout=300):
        pass
    site_request("PATCH", f"/prints/{site_id}", {"stlKey": created["key"], "tags": [t for t in tags if t != MISSING_TAG]})
    log(f"model attached to {site_id}: {path}")
    return True


def gcode_facts(path, material):
    """Weight and slicing settings straight from the gcode (OctoPrint's analysis is often
    missing on this Pi). One pass over the file: ~15 s per 2 MB on the Pi Zero."""
    extruded = e = 0.0
    out = {"supports": False}
    nozzle, bed, layer0 = [], [], False
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith(("G1", "G0")) and "E" in line:
                m = re.search(r" E([-\d.]+)", line)
                if m:
                    e = max(e, float(m[1]))
            elif line.startswith("G92") and " E" in line:
                extruded += e
                m = re.search(r" E([-\d.]+)", line)
                e = float(m[1]) if m else 0.0
                extruded -= e
            elif line.startswith(";"):
                if line.startswith(";LAYER:0"):
                    layer0 = True
                elif line.startswith(";TYPE:SUPPORT"):
                    out["supports"] = True
                elif m := re.match(r";Layer height: ([\d.]+)", line):
                    out["layerHeight"] = float(m[1])
                elif m := re.match(r";LAYER_COUNT:(\d+)", line):
                    out["layers"] = int(m[1])
            elif m := re.match(r"M10[49] S([\d.]+)", line):
                nozzle.append((layer0, float(m[1])))
            elif m := re.match(r"M1[49]0 S([\d.]+)", line):
                bed.append((layer0, float(m[1])))
    for key, temps in (("nozzle", nozzle), ("bed", bed)):
        first = [t for after, t in temps if not after and t][-1:]
        # after layer 1 the target drops a few degrees; bigger drops are Cura's ramps on tiny layers
        rest = [t for after, t in temps if after and first and abs(t - first[0]) <= 10]
        if rest or first:
            out[key] = max(rest) if rest else first[0]
    density = 1.27 if material == "PETG" else 1.24  # g/cm3, 1.75 mm filament
    grams = round((extruded + e) * 3.14159 * 0.875**2 / 1000 * density, 1)
    return grams, out


def send_gcode_facts(site_id, job_name):
    path = os.path.join(UPLOADS_DIR, job_name or "")
    try:
        # lowest CPU priority for this thread only: the Pi Zero is also feeding the printer
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
        grams, settings = gcode_facts(path, material_of(job_name))
        payload = {"settings": settings}
        if grams:
            payload["filamentGrams"] = grams
        site_request("PATCH", f"/prints/{site_id}", payload)
        log(f"gcode facts for {site_id}: {grams} g {settings}")
    except Exception:
        log("gcode facts failed:")
        log(traceback.format_exc())


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


_last_beat = 0


def heartbeat(job_state, temp_payload):
    """Keep the hidden `printer` record fresh even when idle (temps while cooling/preheating,
    and its updatedAt doubles as an "agent/printer alive" signal for the MCP)."""
    global _last_beat
    if time.time() - _last_beat < 30:
        return
    payload = {"printerState": job_state or "Offline", **temp_payload}
    try:
        site_request("PATCH", "/prints/printer", payload)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        site_request("POST", "/prints", {"id": "printer", "title": "printer", "hidden": True, **payload})
    _last_beat = time.time()


def tick(state):
    # /api/job works regardless of connection state; /api/printer (temps)
    # returns 409 when the printer isn't connected at all — fetch job
    # first so a disconnected printer doesn't short-circuit this whole
    # tick before we even get a chance to try reconnecting.
    job = octoprint_get("/api/job")

    job_state = job.get("state", "")
    # "Finishing" is a real intermediate OctoPrint state between "Printing"
    # and "Operational" (seen 2026-08-17: a print that finished 100%
    # successfully got caught here and fell into the close-out branch below
    # with job_state != "Operational", defaulting to "cancelled"). Treat it
    # as still active so we don't close the entry out until OctoPrint
    # actually reports Operational/completion.
    is_active = job_state in ("Printing", "Paused", "Finishing")
    job_name = (job.get("job", {}) or {}).get("file", {}).get("name")
    progress = job.get("progress", {}) or {}
    completion = progress.get("completion") or 0

    try:
        printer = octoprint_get("/api/printer")
        temps = printer.get("temperature", {}) or {}
        nozzle = temps.get("tool0", {}) or {}
        bed = temps.get("bed", {}) or {}
        temp_payload = {
            "nozzleTemp": round(nozzle.get("actual") or 0, 1),
            "nozzleTarget": round(nozzle.get("target") or 0, 1),
            "bedTemp": round(bed.get("actual") or 0, 1),
            "bedTarget": round(bed.get("target") or 0, 1),
        }
    except urllib.error.HTTPError:
        # 409 Printer is not operational — not connected, no temps to report.
        temp_payload = {}

    heartbeat(job_state, temp_payload)

    if is_active:
        if state["site_id"] is None or state["job_name"] != job_name:
            existing = find_existing_printing_entry()
            if existing:
                site_id = existing
                log(f"adopting existing entry {site_id} for {job_name}")
            else:
                created = site_request(
                    "POST",
                    "/prints",
                    {"title": clean_title(job_name), "status": "printing", "startedAt": now_iso(), "material": material_of(job_name)},
                )
                site_id = created["id"]
                log(f"created new entry {site_id} for {job_name}")
            state.update({"site_id": site_id, "job_name": job_name, "last_photo": 0, "model_ok": False, "model_check": 0})
            save_state(state)
            threading.Thread(target=send_gcode_facts, args=(site_id, job_name), daemon=True).start()

        payload = {
            "progressPercent": round(completion, 1),
            "status": "paused" if job_state == "Paused" else "printing",
            **temp_payload,
        }
        if progress.get("printTimeLeft") is not None:  # seconds, OctoPrint's own estimate
            payload["printTimeLeft"] = progress["printTimeLeft"]
        site_request("PATCH", f"/prints/{state['site_id']}", payload)

        now = time.time()
        # ponytail: STL upload runs inline and pauses progress updates while it
        # sends (~1-3 min for a 10MB+ mesh on the Pi Zero); thread it if that bites.
        if not state.get("model_ok") and now - state.get("model_check", 0) >= 30:
            state["model_check"] = now
            try:
                state["model_ok"] = ensure_model(state["site_id"], job_name)
            except Exception:
                log("model attach failed:")
                log(traceback.format_exc())
            save_state(state)

        if photo_due(state.get("last_photo", 0), now):
            try:
                upload_photo(state["site_id"])
                state["last_photo"] = now
                save_state(state)
            except Exception:
                log("photo upload failed:")
                log(traceback.format_exc())
    else:
        disconnected = job_state in ("Closed", "Offline", "") or job_state is None
        if disconnected:
            # Most likely cause: OctoPrint itself just restarted (e.g. the
            # Pi rebooted) and autoconnect is off for this printer — it
            # will sit disconnected forever otherwise. Try to fix that
            # regardless of whether we were tracking a print.
            ensure_connected()

        if state["site_id"] is not None:
            print_time = progress.get("printTime")
            if disconnected or "error" in job_state.lower():
                # Serial connection was lost mid-print (Pi reboot, cable
                # issue, etc.) — the print really did stop, "failed" is
                # more honest than "cancelled" (which implies a deliberate
                # stop while still connected).
                end_status = "failed"
            elif job_state == "Operational" and print_time and completion >= 95:
                end_status = "completed"
            else:
                end_status = "cancelled"

            payload = {"status": end_status, "finishedAt": now_iso(), **temp_payload}
            if print_time:
                payload["durationSeconds"] = int(print_time)
            if end_status == "completed":
                payload["progressPercent"] = 100
                grams = filament_grams(job, job_name)
                if grams:
                    payload["filamentGrams"] = grams
            site_request("PATCH", f"/prints/{state['site_id']}", payload)
            log(f"print ended ({end_status}): {state['site_id']}")
            state.update({"site_id": None, "job_name": None, "last_photo": 0, "model_ok": False, "model_check": 0})
            save_state(state)


def main():
    state = load_state()
    log(f"agent starting, state={state}")
    while True:
        try:
            tick(state)
        except urllib.error.URLError as exc:
            log(f"network error: {exc}")
        except Exception:
            log("error in tick:")
            log(traceback.format_exc())
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
