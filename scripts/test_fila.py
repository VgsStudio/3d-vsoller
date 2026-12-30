"""End-to-end test of the queue without AWS, OctoPrint or a printer: python scripts/test_fila.py (needs boto3).
Real backend code, real print_queue.py and fila.py, fake S3 / OctoPrint / webcam / Home Assistant."""
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "backend", "tests"), os.path.join(HERE, "..", "nuvem")]
import test_jobs  # noqa: E402  sets up the fake table and the env
from app import handler, jobs  # noqa: E402

import print_queue as pq  # noqa: E402
import sincronizar_pasta as sp  # noqa: E402

files, calls = {}, []
octo = {"state": "Offline", "file": None, "plug_works": True, "nozzle": 25, "blank_temps": 0, "light": True}


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def go(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        url = urllib.parse.urlsplit(self.path)
        code, out = 200, b"{}"
        if url.path.startswith("/s3/"):
            if self.command == "PUT":
                files[url.path[4:]] = body
            else:
                out = files[url.path[4:]]
        elif url.path == "/webcam/":
            out = b"\xff\xd8" + b"x" * (30000 if octo["light"] else 9000)
        elif url.path.startswith("/hook/"):
            calls.append(url.path)
            if url.path == "/hook/power" and octo["plug_works"]:
                octo["state"] = "Operational"
        elif url.path == "/api/job":
            out = json.dumps({"state": octo["state"], "job": {"file": {"name": octo["file"]}}}).encode()
        elif url.path == "/api/printer":
            octo["blank_temps"] -= 1
            out = json.dumps({"temperature": {} if octo["blank_temps"] >= 0 else {"tool0": {"actual": octo["nozzle"]}}}).encode()
        elif url.path == "/api/printer/command":
            for c in json.loads(body)["commands"]:
                if c.startswith("M104"):
                    octo["nozzle"] = int(c.split("S")[1])
                if c.startswith(("M104", "G28", "G1")):
                    calls.append(c)
        elif url.path == "/api/files/local":
            code = 201
            calls.append("upload")
        elif url.path.startswith("/api/files/local/"):
            assert json.loads(body) == {"command": "select", "print": True}
            octo.update(state="Printing", file=urllib.parse.unquote(url.path.rsplit("/", 1)[1]))
            calls.append("print")
        else:
            parts = url.path.split("/")
            r = handler.lambda_handler({
                "requestContext": {"http": {"method": self.command}}, "rawPath": url.path,
                "headers": {"x-api-key": self.headers.get("x-api-key")}, "body": body.decode() or None,
                "pathParameters": {"id": parts[2]} if len(parts) > 2 else {},
                "queryStringParameters": dict(urllib.parse.parse_qsl(url.query))}, None)
            code, out = r["statusCode"], r["body"].encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PUT = do_PATCH = go


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
jobs._put_url = lambda k, ct: f"{base}/s3/{k}"
jobs._get_url = lambda k: f"{base}/s3/{k}"
test_jobs.table.rows.clear()

tmp = tempfile.mkdtemp()
pq.STAGE, pq.UPLOADS, pq.OCTO, pq.WEBCAM = tmp + "/stage", tmp + "/uploads", base, base + "/webcam/?action=snapshot"
pq.READY_TIMEOUT, pq.time.sleep = 1, (lambda real: lambda s: real(min(s, 0.05)))(pq.time.sleep)
os.makedirs(pq.STAGE)
os.makedirs(pq.UPLOADS)
pq.env.update(OCTOPRINT_API_KEY="o", VSOLLER_3D_API_KEY="k", VSOLLER_3D_API_BASE=base,
              HA_WEBHOOK_LIGHT=base + "/hook/light", HA_WEBHOOK_POWER=base + "/hook/power")
gcode, model = tmp + "/Peca_PLA.gcode", tmp + "/peca.stl"
with open(gcode, "w") as f:
    f.write("M140 S60\nM109 S215\nG28\nG29\nG92 E0\n;LAYER:0\nG1 X50 Y50 Z0.2 F900\nG1 X60 Y50 E1\n;TIME_ELAPSED:60\n")
with open(model, "wb") as f:
    f.write(b"solid x")
cenv = {**os.environ, "VSOLLER_3D_API_BASE": base, "VSOLLER_3D_API_KEY": "k"}


def fila(*args, ok=True):
    r = subprocess.run([sys.executable, os.path.join(HERE, "..", "nuvem", "fila.py"), *args], env=cenv, capture_output=True, text=True)
    assert (r.returncode == 0) == ok, r.stdout + r.stderr
    return r.stdout.strip()


def status(j):
    return test_jobs.table.rows[j]["status"]


def new():
    j = fila("enviar", gcode, model, "--filamento", "fil-pla-branco", "--titulo", "Peça ../x", "--pasta", "../GADGETS/Peça")
    pq.tick()
    assert status(j) == "awaiting_confirmation"
    return j, fila("foto", j, tmp + "/mesa.jpg")


assert test_jobs.call("POST", "/filaments", {"material": "PLA", "color": "Branco", "hex": "#F2F2EE", "measuredGrams": 500})[0] == 201
fila("enviar", gcode, model, "--filamento", "fil-nao-existe", "--titulo", "X", ok=False)

# happy path: nothing but the light is touched before the confirmation
job, key = new()
pq.tick()
assert calls == ["/hook/light"], calls
fila("confirmar", job, "wrong", ok=False)
fila("confirmar", job, key)
pq.tick()
assert status(job) == "started" and calls == ["/hook/light", "upload", "/hook/power", "print"], (status(job), calls)
assert os.listdir(pq.UPLOADS) == ["Peca_PLA.stl"]
entry = next(r for r in test_jobs.table.rows.values() if r["category"] == "print")
assert entry["status"] == "queued" and entry["title"] == "Peça ../x"

# printer busy: a new job waits without a photo; the running print is left alone
calls.clear()
j2 = fila("enviar", gcode, model, "--filamento", "fil-pla-branco", "--titulo", "B")
pq.tick()
assert status(j2) == "ready" and not calls

# plug does not bring the printer up: fails, never prints
octo.update(state="Offline", plug_works=False)
pq.tick()
fila("confirmar", j2, fila("foto", j2, tmp + "/m.jpg"))
pq.tick()
assert status(j2) == "failed" and "print" not in calls, calls

# died in the middle of starting: reported as failed, not started again
j3, key = new()
fila("confirmar", j3, key)
pq.site(f"/jobs/{j3}", "PATCH", {"status": "starting"})
pq.tick(first=True)
assert status(j3) == "failed" and "print" not in calls

# corrupted upload never reaches the printer
j4 = fila("enviar", gcode, model, "--filamento", "fil-pla-branco", "--titulo", "D")
files[f"jobs/{j4}/Peca_PLA.gcode.gz"] = files[f"jobs/{j4}/peca.stl.gz"]
pq.tick()
assert status(j4) == "failed"

# filament outside the printer: heat to load, then print only after the confirmation
def heated():
    octo.update(state="Offline", plug_works=True, nozzle=25)
    j, k = new()
    calls.clear()
    fila("aquecer", j)
    pq.tick()
    assert status(j) == "heated" and calls == ["/hook/power", "M104 S215"], (status(j), calls)
    pq.tick()
    assert status(j) == "heated" and octo["nozzle"] == 215 and "print" not in calls
    return j, k


j, key = heated()
fila("confirmar", j, key)
pq.tick()
assert status(j) == "started" and calls[-1] == "print"
pq.tick()
assert not os.path.isfile(pq.heat_file()) and octo["nozzle"] == 215  # never cools a running print

j, key = heated()
fila("cancelar", j)
pq.tick()
assert octo["nozzle"] == 0 and not os.path.isfile(pq.heat_file())


def expire():
    with open(pq.heat_file(), "w") as f:
        json.dump({"job": j, "at": pq.time.time() - pq.HEAT_MAX_AGE - 1}, f)


# forgotten: the nozzle goes off even with the site unreachable
j, key = heated()
expire()
real_site, pq.site = pq.site, None
try:
    pq.tick()
except TypeError:
    pass
pq.site = real_site
assert octo["nozzle"] == 0
pq.tick()
assert status(j) == "awaiting_confirmation" and "print" not in calls  # new photo, new confirmation
fila("confirmar", j, key, ok=False)
fila("cancelar", j)

# USB drops while hot: keeps trying until the printer answers
j, key = heated()
fila("cancelar", j)
octo["state"] = "Offline"
pq.tick()
assert octo["nozzle"] == 215 and os.path.isfile(pq.heat_file())
octo["state"] = "Operational"
pq.tick()
assert octo["nozzle"] == 0 and not os.path.isfile(pq.heat_file())

# process died while heating
j, key = heated()
test_jobs.table.rows[j]["status"] = "heating"
pq.tick(first=True)
assert octo["nozzle"] == 0 and status(j) == "awaiting_confirmation"
fila("cancelar", j)
octo["state"] = "Operational"

# just connected: OctoPrint is Operational before the first temperature reading
octo["blank_temps"] = 2
j, key = heated()
fila("cancelar", j)
pq.tick()

# bed out of the frame: moves only when asked, only Y, only once
octo.update(state="Offline", plug_works=True)
j, key = new()
calls.clear()
fila("nova-foto", j, "--mesa", "110")
pq.tick()
assert status(j) == "awaiting_confirmation" and calls == ["/hook/power", "G28 Y", "G1 Y110 F3000", "/hook/light"], calls
fila("confirmar", j, key, ok=False)  # the old photo no longer counts
calls.clear()
fila("nova-foto", j)
pq.tick()
assert calls == ["/hook/light"], calls
fila("nova-foto", j, "--mesa", "300", ok=False)
fila("cancelar", j)

# lamp broken at night: a black photo never gets to the confirmation
octo["light"] = False
calls.clear()
j = fila("enviar", gcode, model, "--filamento", "fil-pla-branco", "--titulo", "E")
pq.tick()
assert status(j) == "failed" and calls == ["/hook/light"] * 2, (status(j), calls)
octo["light"] = True

# PC sync: inside the root, once, never overwriting
sp.API, os.environ["VSOLLER_3D_API_KEY"] = base, "k"
root = tmp + "/3D"
os.makedirs(root + "/GADGETS/Peça/files")
with open(root + "/GADGETS/Peça/files/peca.stl", "w") as f:
    f.write("mine")
sp.sync(root)
sp.sync(root)
got = sorted(os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/") for d, _, ns in os.walk(root) for n in ns)
assert len(got) == 3 and open(root + "/GADGETS/Peça/files/peca.stl").read() == "mine", got
assert re.search(r"peca_[0-9a-f]{6}\.stl", " ".join(got)) and "GADGETS/Peça/gcode/Peca_PLA.gcode" in got
print("fila ok")
