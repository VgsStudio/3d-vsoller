"""End-to-end test of the queue without AWS, OctoPrint or a printer: python scripts/test_fila.py (needs boto3).
Real backend code, real print_queue.py and fila.py, fake S3 / OctoPrint / webcam / Home Assistant."""
import base64
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "backend", "tests"), os.path.join(HERE, "..", "nuvem")]
import test_jobs  # noqa: E402  sets up the fake table and the env
from app import handler, jobs  # noqa: E402

import approval  # noqa: E402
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
            if url.path == "/hook/light" and octo.get("expiring"):  # request ignored, then the 60 s run out
                octo.update(expiring=False, light=False)
            elif url.path == "/hook/light" and octo.get("lamp_ok"):
                octo["light"] = True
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
pq.FILES_FROM = base + "/s3/"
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


def keypair(name):
    """A stand-in for the phone: same kind of key and signature as a passkey."""
    path = f"{tmp}/{name}.pem"
    subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", path], check=True)
    der = subprocess.run(["openssl", "ec", "-in", path, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    return path, base64.b64encode(der).decode()


phone, public = keypair("phone")
intruder, _ = keypair("intruder")
approval.APPROVERS = tmp + "/approvers"
with open(approval.APPROVERS, "w") as f:
    f.write("# iPhone\n" + public + "\n")


def sign(j, action, key=None, flags=5, origin="https://3d.vsoller.com.br"):
    """What the approval page does: signs the photo it shows."""
    row = test_jobs.table.rows[j]
    text = "|".join(("v1", action, j, row["gcodeMd5"], hashlib.sha256(files[row["bedKey"]]).hexdigest(), row["nonce"]))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest()).decode().rstrip("=")
    client = json.dumps({"type": "webauthn.get", "challenge": challenge, "origin": origin}).encode()
    auth = hashlib.sha256(b"3d.vsoller.com.br").digest() + bytes([flags]) + b"\0\0\0\1"
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key or phone], check=True, capture_output=True,
                         input=auth + hashlib.sha256(client).digest()).stdout
    enc = {k: base64.b64encode(v).decode() for k, v in (("authenticatorData", auth), ("clientDataJSON", client), ("signature", sig))}
    return {"action": action, "bedKey": row["bedKey"], **enc}


def send(j, body, ok=True):
    req = urllib.request.Request(f"{base}/approvals/{j}?t={test_jobs.table.rows[j]['approvalToken']}", json.dumps(body).encode(), method="POST")
    try:
        code = urllib.request.urlopen(req).status
    except urllib.error.HTTPError as exc:
        code = exc.code
    assert (code == 200) == ok, code


def approve(j, action, **kw):
    send(j, sign(j, action, **kw))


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
for forbidden in ("confirmed", "heat_requested"):  # the key Claude has approves nothing
    try:
        pq.site(f"/jobs/{job}", "PATCH", {"status": forbidden, "bedKey": test_jobs.table.rows[job]["bedKey"], "approval": sign(job, "imprimir")})
        raise AssertionError(forbidden)
    except urllib.error.HTTPError as exc:
        assert exc.code == 409
fila("confirmar", job, key, ok=False)
send(job, {**sign(job, "imprimir"), "bedKey": "other"}, ok=False)
approve(job, "imprimir")
pq.tick()
assert status(job) == "started" and calls == ["/hook/light", "/hook/light", "upload", "/hook/power", "print"], (status(job), calls)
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
approve(j2, "imprimir")
pq.tick()
assert status(j2) == "failed" and "print" not in calls, calls

# died in the middle of starting: reported as failed, not started again
j3, key = new()
approve(j3, "imprimir")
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
    approve(j, "aquecer")
    pq.tick()
    assert status(j) == "heated" and calls == ["/hook/power", "G1 Z50 F600", "G28 X Y", "G1 X110 Y110 F3000", "M104 S215"], (status(j), calls)  # up, middle, then heat
    pq.tick()
    assert status(j) == "heated" and octo["nozzle"] == 215 and "print" not in calls
    return j, k


j, key = heated()
approve(j, "imprimir")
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
old = sign(j, "imprimir")
approve(j, "mesa:110")
pq.tick()
assert status(j) == "awaiting_confirmation" and calls == ["/hook/power", "G28 Y", "G1 Y110 F3000", "/hook/light"], calls
send(j, old, ok=False)  # the old photo no longer counts
calls.clear()
fila("nova-foto", j)
pq.tick()
assert calls == ["/hook/light"], calls
approve(j, "mesa:300")
calls.clear()
pq.tick()
assert status(j) == "failed" and not calls

# lamp broken at night: a black photo never gets to the confirmation
octo["light"] = False
calls.clear()
j = fila("enviar", gcode, model, "--filamento", "fil-pla-branco", "--titulo", "E")
pq.tick()
assert status(j) == "failed" and calls == ["/hook/light"] * 2, (status(j), calls)
octo["light"] = True

# whatever the API says, the Raspberry only acts on a good signature for this photo, this action and this moment
def refused(kw=None, action="imprimir", tamper=None, wanted="confirmed"):
    octo.update(state="Operational", nozzle=25)
    j, _ = new()
    calls.clear()
    row = test_jobs.table.rows[j]
    if tamper:
        tamper(j, row)
    else:
        given = sign(j, action, **(kw or {}))
        row["approval"] = {k: given[k] for k in given if k != "bedKey"}
    row.update(status=wanted, confirmedAt=int(pq.time.time()), heatRequestedAt=int(pq.time.time()))
    pq.tick()
    assert status(j) == "failed" and not calls and octo["nozzle"] == 25, (status(j), calls)
    return row["error"]


refused(tamper=lambda j, row: None)  # status changed straight in the database
refused({"key": intruder})
refused({"flags": 1})  # no Face ID
refused({"origin": "https://example.com"})
refused(action="aquecer")
refused(action="imprimir", wanted="heat_requested")


def other_photo(j, row):
    given = sign(j, "imprimir")
    files[row["bedKey"]] = b"another photo"
    row["approval"] = sign(j, "imprimir")
    assert row["approval"]["clientDataJSON"] != given["clientDataJSON"]


refused(tamper=other_photo)


def other_file(j, row):
    row["approval"] = sign(j, "imprimir")
    with open(os.path.join(pq.STAGE, j, "Peca_PLA.gcode"), "a") as f:
        f.write("M104 S300\n")


assert "arquivo" in refused(tamper=other_file)


def aged(j, row):
    row["approval"] = sign(j, "imprimir")
    q = os.path.join(pq.STAGE, j, "pergunta.json")
    with open(q) as f:
        data = json.load(f)
    with open(q, "w") as f:
        json.dump({**data, "at": data["at"] - approval.MAX_AGE - 1}, f)


refused(tamper=aged)
real, approval.APPROVERS = approval.APPROVERS, tmp + "/nobody"
assert "cadastrado" in refused()
approval.APPROVERS = real

# the ok given before the filament went in does not print
octo.update(state="Offline", nozzle=25)
j, _ = new()
early = sign(j, "imprimir")
approve(j, "aquecer")
pq.tick()
assert status(j) == "heated"
send(j, early)
calls.clear()
pq.tick()
assert status(j) == "failed" and "print" not in calls and "upload" not in calls
pq.tick()
assert octo["nozzle"] == 0

# lamp fails between the photo and the ok: does not start in the dark
j, _ = new()
approve(j, "imprimir")
octo["light"] = False
calls.clear()
pq.tick()
assert status(j) == "failed" and calls == ["/hook/light"] * 2, (status(j), calls)
octo["light"] = True

# a file the cloud script would refuse is refused here too, however it got into the queue
for bad in ("G29\n", "G1 X60"):
    text = open(gcode).read().replace(bad, "" if bad == "G29\n" else "G1 X260")
    row = test_jobs.call("POST", "/jobs", {"title": "F", "gcodeName": "f_PLA.gcode", "modelName": "f.stl",
                                           "gcodeMd5": hashlib.md5(text.encode()).hexdigest(), "modelMd5": hashlib.md5(b"solid x").hexdigest()})[1]
    files[row["gcodeKey"]], files[row["modelKey"]] = pq.gzip.compress(text.encode()), pq.gzip.compress(b"solid x")
    pq.site(f"/jobs/{row['id']}", "PATCH", {"status": "ready"})
    calls.clear()
    pq.tick()
    assert status(row["id"]) == "failed" and "recusado" in test_jobs.table.rows[row["id"]]["error"] and not calls

# the lamp, and only the lamp, on request, also while printing; once per request
octo["state"] = "Printing"
calls.clear()
pq.site("/light", "POST", {})
pq.tick()
pq.tick()
assert calls == ["/hook/light"] and os.path.isfile(pq.STAGE + "/photo-now"), calls
octo["state"] = "Operational"

# photos during a night print: the lamp is asked for before each one, and again if one comes out dark
os.environ.update(OCTOPRINT_API_KEY="o", VSOLLER_3D_API_KEY="k", VSOLLER_3D_API_BASE=base, HA_WEBHOOK_LIGHT=base + "/hook/light")
import pi_agent as pa  # noqa: E402

pa.OCTOPRINT_BASE, pa.site_request = base, lambda *a: {"uploadUrl": base + "/s3/live.jpg", "key": "live.jpg"}
# at night the lamp is off most of the time: a photo every 5 min, or right away when the light was asked for
pa.PHOTO_NOW, noon, night = pq.STAGE + "/photo-now", 15 * 3600, 24 * 3600  # 12h and 21h in Brasília
assert pa.photo_due(night - 10, night) and not pa.photo_due(night - 10, night)
assert not pa.photo_due(night - 299, night) and pa.photo_due(night - 300, night) and pa.photo_due(noon - 60, noon)
for night, lit, asked in ((True, True, 1), (True, True, 1), (True, False, 2), (False, False, 0)):
    pa.is_night, octo["light"] = (lambda n: lambda: n)(night), lit
    calls.clear()
    pa.upload_photo("p")
    assert calls == ["/hook/light"] * asked, (night, lit, calls)
# the lamp's 60 s run out right after an ignored request: the second one lights it, during the print and for the bed photo
pa.is_night, sent = lambda: True, lambda: len(files["live.jpg"])
for shoot in (lambda: (pa.upload_photo("p"), sent())[1], lambda: len(pq.snapshot())):
    octo.update(light=True, expiring=True, lamp_ok=True)
    calls.clear()
    assert shoot() >= pa.DARK and calls == ["/hook/light"] * 2, calls
octo.update(light=True, lamp_ok=False)

# an API that was tampered with cannot make the Raspberry write outside the job's folder (the approvers' list lives nearby)
octo.update(state="Operational", light=True)
for field, bad in (("gcodeName", "../../approvers.gcode"), ("modelName", "gcode-ok-" + "0" * 32), ("gcodeName", "pergunta.json"),
                   ("modelName", "/etc/x.stl"), ("gcodeMd5", "../x")):
    j = fila("enviar", gcode, model, "--filamento", "fil-pla-branco", "--titulo", "Peça")
    test_jobs.table.rows[j][field] = bad
    before = sorted(os.listdir(tmp))
    pq.tick()
    assert status(j) == "failed" and "inválido" in test_jobs.table.rows[j]["error"], (field, status(j))
    assert sorted(os.listdir(tmp)) == before and not os.path.exists(os.path.join(pq.STAGE, j)), field
good = {"id": "job-0123abcd", "gcodeName": "A_PLA.gcode", "modelName": "a.3mf", "gcodeMd5": "0" * 32, "modelMd5": "1" * 32,
        "gcodeUrl": base + "/s3/a", "modelUrl": base + "/s3/b"}
assert pq.well_formed(good)
for field, bad in (("id", "job-../x"), ("id", "printer"), ("gcodeUrl", "file:///etc/passwd"), ("modelUrl", None), ("gcodeName", ".gcode")):
    assert not pq.well_formed({**good, field: bad}), (field, bad)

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
