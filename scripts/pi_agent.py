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


def upload_photo(site_id):
    img = octoprint_get_binary("/webcam/?action=snapshot")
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
            state.update({"site_id": site_id, "job_name": job_name, "last_photo": 0})
            save_state(state)

        payload = {
            "progressPercent": round(completion, 1),
            "status": "paused" if job_state == "Paused" else "printing",
            **temp_payload,
        }
        if progress.get("printTimeLeft") is not None:  # seconds, OctoPrint's own estimate
            payload["printTimeLeft"] = progress["printTimeLeft"]
        site_request("PATCH", f"/prints/{state['site_id']}", payload)

        now = time.time()
        if now - state.get("last_photo", 0) >= PHOTO_INTERVAL:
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
            state.update({"site_id": None, "job_name": None, "last_photo": 0})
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
