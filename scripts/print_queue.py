#!/usr/bin/env python3
"""Runs ON the Raspberry Pi next to pi_agent.py (stdlib only). Pulls print jobs from the private queue of
api.3d.vsoller.com.br: outbound HTTPS only, nothing at home is reachable from the internet.

ready                 -> download gcode + model, check md5, light on, photo of the bed -> awaiting_confirmation
confirmed             -> (the API only accepts this for a recent photo) plug on, wait for the printer, print -> started
heat_requested        -> plug on, nozzle hot so the person can load the filament -> heated -> confirmed as above.
                         Without a confirmation in 15 min the nozzle is turned off again.
ready + "mesa:N" approved -> the person asked for the whole bed in the photo: plug on, bed moved to Y=N, then the photo.
light requested       -> lamp on, any time, also while printing.

Printing, heating and moving the bed each need Vitor's own signature, checked here (approval.py): the status coming from the
API is not enough. Never touches a running print, never cuts the power.

~/.vsoller3d_agent.env (chmod 600), besides what pi_agent.py uses:
    HA_WEBHOOK_LIGHT=http://<home-assistant>:8123/api/webhook/...   lights the bed for the photo
    HA_WEBHOOK_POWER=http://<home-assistant>:8123/api/webhook/...   turns the printer plug on
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

import approval
import fatiar  # nuvem/fatiar.py, copied next to this file: same gcode rules as in the cloud

ENV_FILE = os.path.expanduser("~/.vsoller3d_agent.env")
STAGE = os.path.expanduser("~/print_queue")
UPLOADS = os.path.expanduser("~/.octoprint/uploads")
OCTO = "http://127.0.0.1:5000"  # straight to OctoPrint, haproxy adds load on the Pi Zero
WEBCAM = "http://127.0.0.1/webcam/?action=snapshot"
POLL = 20
READY_TIMEOUT = 240
HEAT_MAX_AGE = 15 * 60
MAX_NOZZLE = 250
MAX_Y = 220
DARK = 20000  # bytes: this webcam's snapshots are 25-58 kB with the lamp on and under 18 kB in the dark
BUSY = ("Printing", "Paus", "Resuming", "Starting", "Finishing", "Cancelling")

env = {}


def load_env():
    with open(ENV_FILE) as f:
        for line in f:
            key, sep, value = line.strip().partition("=")
            if sep and not key.startswith("#"):
                env[key.strip()] = value.strip()
    missing = [k for k in ("OCTOPRINT_API_KEY", "VSOLLER_3D_API_KEY", "HA_WEBHOOK_LIGHT", "HA_WEBHOOK_POWER") if not env.get(k)]
    if missing:
        sys.exit(f"missing in {ENV_FILE}: {', '.join(missing)}")


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def call(url, headers, method="GET", payload=None, timeout=20):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={**headers, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
    return json.loads(body) if body else None


def site(path, method="GET", payload=None):
    base = env.get("VSOLLER_3D_API_BASE", "https://api.3d.vsoller.com.br")
    return call(base + path, {"x-api-key": env["VSOLLER_3D_API_KEY"]}, method, payload)


def octo(path, method="GET", payload=None, timeout=30):
    return call(OCTO + path, {"X-Api-Key": env["OCTOPRINT_API_KEY"]}, method, payload, timeout)


def webhook(name):
    with urllib.request.urlopen(urllib.request.Request(env[name], data=b"", method="POST"), timeout=15):
        pass


def printer_state():
    return octo("/api/job").get("state") or "Offline"


class JobError(Exception):
    """Message is shown to the person who asked for the print."""


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 18), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, dest, md5):
    """Download .gz, gunzip while hashing. Leaves nothing behind when the content is not the expected one."""
    if os.path.isfile(dest) and md5_of(dest) == md5:
        return
    part, h = dest + ".part", hashlib.md5()
    with urllib.request.urlopen(url, timeout=60) as resp, gzip.GzipFile(fileobj=resp) as src, open(part, "wb") as out:
        for chunk in iter(lambda: src.read(1 << 18), b""):
            h.update(chunk)
            out.write(chunk)
    if h.hexdigest() != md5:
        os.remove(part)
        raise JobError("o arquivo chegou diferente no Raspberry")
    os.replace(part, dest)


FILES_FROM = "https://"  # where gcode and model may be downloaded from
_JOB_ID = re.compile(r"job-[0-9a-f]{8}")
_FILE = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,150}\.(%s)"
_GCODE, _MODEL, _MD5 = re.compile(_FILE % "gcode", re.I), re.compile(_FILE % "stl|3mf", re.I), re.compile(r"[0-9a-f]{32}")


def well_formed(job):
    """What the API sends becomes paths on this disk, next to the list of phones that may approve. Only plain names in
    the job's own folder get through, so nothing the API says can write anywhere else."""
    text = {k: job.get(k) if isinstance(job.get(k), str) else "" for k in
            ("id", "gcodeName", "modelName", "gcodeMd5", "modelMd5", "gcodeUrl", "modelUrl")}
    return bool(_JOB_ID.fullmatch(text["id"]) and _GCODE.fullmatch(text["gcodeName"]) and _MODEL.fullmatch(text["modelName"])
                and _MD5.fullmatch(text["gcodeMd5"]) and _MD5.fullmatch(text["modelMd5"])
                and text["gcodeUrl"].startswith(FILES_FROM) and text["modelUrl"].startswith(FILES_FROM))


def job_dir(job):
    return os.path.join(STAGE, job["id"])


def question(job):
    return os.path.join(job_dir(job), "pergunta.json")


def approved(job, kind):
    try:
        return approval.check(question(job), job, kind)
    except approval.Denied as exc:
        raise JobError(str(exc)) from None


def snapshot():
    """Photo with the lamp on, or JobError: nobody can judge the bed, or follow a print, in the dark."""
    for _ in range(2):
        webhook("HA_WEBHOOK_LIGHT")
        time.sleep(6)  # lamp on + camera exposure
        with urllib.request.urlopen(WEBCAM, timeout=20) as resp:
            photo = resp.read()
        if len(photo) >= DARK:
            return photo
    if len(photo) < 1000:
        raise JobError("a câmera da impressora não mandou imagem")
    raise JobError("a foto da mesa saiu escura mesmo com a luz ligada; acenda a luz do sótão e peça de novo")


def move_bed(job):
    """Slides the bed so all of it fits in the photo. Only signed (someone may have a hand in there), and only Y:
    homing X or Z could drive the nozzle into a piece left on the bed."""
    if not job.get("approval") or not approval.pending(question(job)):  # answered already: a retry never moves it again
        return
    m = re.fullmatch(r"mesa:(\d{1,3})", approved(job, "mesa"))
    if not m or int(m[1]) > MAX_Y:
        raise JobError(f"posição da mesa fora do limite (0 a {MAX_Y})")
    webhook("HA_WEBHOOK_POWER")
    wait_ready()
    octo("/api/printer/command", "POST", {"commands": ["G28 Y", "G90", f"G1 Y{m[1]} F3000"]})
    time.sleep(15)  # homing + travel


def check_gcode(job):
    """Refuses what leaves the bed, skips the levelling or runs too hot. Once per file: slow on the Pi Zero."""
    done = os.path.join(job_dir(job), "gcode-ok-" + job["gcodeMd5"])
    if os.path.isfile(done):
        return
    try:
        fatiar.check(os.path.join(job_dir(job), job["gcodeName"]))
    except SystemExit as exc:
        raise JobError(f"arquivo recusado: {exc}") from None
    open(done, "w").close()


def prepare(job):
    os.makedirs(job_dir(job), exist_ok=True)
    fetch(job["gcodeUrl"], os.path.join(job_dir(job), job["gcodeName"]), job["gcodeMd5"])
    fetch(job["modelUrl"], os.path.join(job_dir(job), job["modelName"]), job["modelMd5"])
    check_gcode(job)
    move_bed(job)
    photo = snapshot()
    up = site(f"/jobs/{job['id']}/bed-upload", "POST", {})
    put = urllib.request.Request(up["uploadUrl"], data=photo, method="PUT", headers={"Content-Type": "image/jpeg"})
    with urllib.request.urlopen(put, timeout=60):
        pass
    nonce = approval.ask(question(job), job["gcodeMd5"], hashlib.sha256(photo).hexdigest())
    site(f"/jobs/{job['id']}", "PATCH", {"status": "awaiting_confirmation", "bedKey": up["key"], "nonce": nonce})
    log(f"{job['id']} photo sent, waiting for confirmation")


def wait_ready():
    deadline = time.time() + READY_TIMEOUT
    while time.time() < deadline:
        try:
            state = printer_state()
            if state == "Operational":
                return
            if state.startswith(BUSY):
                raise JobError(f"a impressora ficou ocupada ({state})")
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(5)
    raise JobError("a impressora não ligou ou não conectou ao OctoPrint")


def upload_to_octoprint(job):
    """curl streams the multipart body; building it in Python would hold the gcode in the Pi Zero's memory."""
    path = os.path.join(job_dir(job), job["gcodeName"])
    # the key goes through stdin so it never shows in the process list
    cfg = f'header = "X-Api-Key: {env["OCTOPRINT_API_KEY"]}"\n'
    run = subprocess.run(
        ["curl", "-s", "-m", "600", "-K", "-", "-o", "/dev/null", "-w", "%{http_code}", "-F", f"file=@{path}",
         "-F", "print=false", OCTO + "/api/files/local"], input=cfg, capture_output=True, text=True)
    if run.stdout.strip() != "201":
        raise JobError(f"o OctoPrint recusou o arquivo (HTTP {run.stdout.strip() or run.returncode})")


def start(job):
    approved(job, "imprimir")
    if md5_of(os.path.join(job_dir(job), job["gcodeName"])) != job["gcodeMd5"]:
        raise JobError("o arquivo no Raspberry não é o que foi aprovado")
    snapshot()  # the lamp may have failed since the bed photo
    # claims the job first: if this process dies midway the job is never started twice
    site(f"/jobs/{job['id']}", "PATCH", {"status": "starting"})
    base = os.path.splitext(job["gcodeName"])[0]
    shutil.copyfile(os.path.join(job_dir(job), job["modelName"]),
                    os.path.join(UPLOADS, base + os.path.splitext(job["modelName"])[1].lower()))
    upload_to_octoprint(job)
    webhook("HA_WEBHOOK_POWER")
    wait_ready()
    entry = site("/prints", "POST", {"title": job["title"], "description": job.get("description") or "",
                                     "material": job.get("material") or "", "status": "queued"})
    try:
        octo("/api/files/local/" + urllib.parse.quote(job["gcodeName"]), "POST", {"command": "select", "print": True}, 60)
        deadline = time.time() + 90
        while not printer_state().startswith(BUSY):
            if time.time() > deadline:
                raise JobError("o OctoPrint aceitou o arquivo, mas a impressão não começou")
            time.sleep(3)
    except Exception:
        site(f"/prints/{entry['id']}", "PATCH", {"hidden": True, "status": "cancelled"})
        raise
    site(f"/jobs/{job['id']}", "PATCH", {"status": "started", "printId": entry["id"]})
    log(f"{job['id']} printing {job['gcodeName']}")


def heat_file():
    return os.path.join(STAGE, "heating.json")  # on disk: a restarted process still knows it must cool the nozzle


def cool():
    """Heater off unless something is printing. The marker only goes away once OctoPrint took the command."""
    state = printer_state()
    if state == "Operational":
        octo("/api/printer/command", "POST", {"commands": ["M104 S0", "M140 S0"]})
        log("nozzle off")
    elif not state.startswith(BUSY):
        return  # USB dropped or still connecting, the nozzle may still be hot: try again on the next tick
    os.remove(heat_file())


def heat_watchdog():
    """Runs before any call to the site, so it works with the internet down."""
    if not os.path.isfile(heat_file()):
        return None
    with open(heat_file()) as f:
        mark = json.load(f)
    if not 0 <= time.time() - mark["at"] <= HEAT_MAX_AGE:
        cool()
    return mark["job"]


def load_temperature(job):
    with open(os.path.join(job_dir(job), job["gcodeName"]), errors="replace") as f:
        for line in f:
            m = re.match(r"M10[49] .*?S(\d+)", line)
            if m and int(m[1]):
                if int(m[1]) > MAX_NOZZLE:
                    raise JobError(f"temperatura do bico alta demais ({m[1]} °C)")
                return int(m[1])
    raise JobError("não achei a temperatura do bico no arquivo")


def nozzle_temp():
    # right after connecting, OctoPrint is Operational but has no temperature reading yet
    return ((octo("/api/printer").get("temperature") or {}).get("tool0") or {}).get("actual") or 0


# Vitor's rule: nozzle up and over the middle of the bed before it heats, so there is room for his hands. Up first and
# relative (nothing is homed after power-on), and Z is never homed: that would drive the nozzle into a piece left there.
TO_THE_MIDDLE = ["G91", "G1 Z50 F600", "G90", "G28 X Y", "G1 X110 Y110 F3000", "M400"]  # M400 = wait until it is there


def heat(job):
    approved(job, "aquecer")
    site(f"/jobs/{job['id']}", "PATCH", {"status": "heating"})
    target = load_temperature(job)
    webhook("HA_WEBHOOK_POWER")
    wait_ready()
    with open(heat_file(), "w") as f:
        json.dump({"job": job["id"], "at": time.time()}, f)
    octo("/api/printer/command", "POST", {"commands": [*TO_THE_MIDDLE, f"M104 S{target}"]})
    deadline = time.time() + READY_TIMEOUT + 60  # the move comes first
    while nozzle_temp() < target - 3:
        if time.time() > deadline:
            raise JobError("o bico não chegou à temperatura")
        time.sleep(5)
    # asks again: the ok to print has to come after the filament went in
    site(f"/jobs/{job['id']}", "PATCH", {"status": "heated", "nonce": approval.ask(question(job), job["gcodeMd5"])})
    log(f"{job['id']} nozzle at {target}, waiting for the filament")


def fail(job, message):
    log(f"{job['id']} failed: {message}")
    site(f"/jobs/{job['id']}", "PATCH", {"status": "failed", "error": message})


def recover(job):
    """A job left in `starting` means this process died midway. Report what the printer is really doing."""
    current = octo("/api/job")
    name = ((current.get("job") or {}).get("file") or {}).get("name")
    if name == job["gcodeName"] and (current.get("state") or "").startswith(BUSY):
        site(f"/jobs/{job['id']}", "PATCH", {"status": "started"})
    else:
        fail(job, "o Raspberry reiniciou no meio do início; peça de novo")


def clean_stage(active_ids):
    for name in os.listdir(STAGE):
        if name.startswith("job-") and name not in active_ids:
            shutil.rmtree(os.path.join(STAGE, name), ignore_errors=True)


def light_on_request():
    try:
        if site("/light")["wanted"]:
            webhook("HA_WEBHOOK_LIGHT")
            open(os.path.join(STAGE, "photo-now"), "w").close()  # pi_agent.py: a photo while the lamp is on
            site("/light", "POST", {"lit": True})
            log("light on, as requested")
    except (urllib.error.URLError, OSError, KeyError) as exc:  # the lamp never holds up the queue
        log(f"light request failed: {type(exc).__name__}")


def tick(first=False):
    heated = heat_watchdog()
    light_on_request()
    jobs = [j for j in site("/jobs?active=1")["items"] if _JOB_ID.fullmatch(str(j.get("id")))]
    if heated and os.path.isfile(heat_file()):
        if next((j["status"] for j in jobs if j["id"] == heated), None) not in ("heated", "confirmed"):
            cool()  # cancelled, failed, or this process died while heating
    if not os.path.isfile(heat_file()):
        for j in jobs:
            if j["status"] in ("heating", "heated"):  # timed out: back to a fresh photo
                site(f"/jobs/{j['id']}", "PATCH", {"status": "ready"})
                j["status"] = "ready"
    clean_stage({j["id"] for j in jobs})
    if first:
        for j in jobs:
            if j["status"] == "starting":
                recover(j)
    todo = [j for j in jobs if j["status"] in ("ready", "heat_requested", "confirmed")]
    if os.path.isfile(heat_file()):  # hot nozzle waiting: a slow preparation must not hold up the watchdog
        todo = [j for j in todo if j["status"] != "ready"]
    if not todo:
        return
    if printer_state().startswith(BUSY):
        for j in todo:
            if j["status"] != "ready":
                fail(j, "a impressora já está imprimindo outra peça")
        return
    # one at a time, what the person is waiting for first
    order = ("confirmed", "heat_requested", "ready")
    chosen = min(todo, key=lambda j: order.index(j["status"]))
    job = site(f"/jobs/{chosen['id']}")
    if job.get("id") != chosen["id"] or not well_formed(job):
        fail(chosen, "o pedido chegou com nome de arquivo ou endereço inválido")
        return
    try:
        {"confirmed": start, "heat_requested": heat, "ready": prepare}[job["status"]](job)
    except JobError as exc:
        fail(job, str(exc))
    except urllib.error.HTTPError as exc:
        fail(job, f"erro HTTP {exc.code} em {urllib.parse.urlsplit(exc.url).path}")
    except Exception as exc:
        if job["status"] == "ready":  # network hiccup while preparing: stays `ready`, next tick retries
            raise
        log(traceback.format_exc())
        fail(job, f"falha ao iniciar ({type(exc).__name__})")


def main():
    load_env()
    os.makedirs(STAGE, exist_ok=True)
    log("print queue starting")
    first = True
    while True:
        try:
            tick(first)
            first = False
        except (urllib.error.URLError, OSError) as exc:
            log(f"network error: {exc}")
        except Exception:
            log(traceback.format_exc())
        time.sleep(POLL)


if __name__ == "__main__":
    main()
