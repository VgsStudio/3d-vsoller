"""Checks, ON the Raspberry, that Vitor himself approved an action: a passkey signature (Face ID) made on the approval page.
The private key never leaves his devices, so neither Claude, nor the API, nor the admin key can produce one.
Stdlib + the openssl command.

~/.vsoller3d_approvers holds one public key per line (base64, shown by https://3d.vsoller.com.br/ok). No file = nothing runs."""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time

APPROVERS = os.path.expanduser("~/.vsoller3d_approvers")
SITE = "3d.vsoller.com.br"
MAX_AGE = 40 * 60  # photo (30 min, checked by the API) + time for the Raspberry to act


class Denied(Exception):
    pass


def b64(text):
    text = text.replace("+", "-").replace("/", "_").rstrip("=")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def fingerprint(line):
    return hashlib.sha256(b64(line)).hexdigest()[:8]


def approvers():
    if not os.path.isfile(APPROVERS):
        return []
    with open(APPROVERS) as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def _load(path):
    with open(path) as f:
        return json.load(f)


def ask(path, md5, photo_sha=None):
    """New question to sign, kept on this disk. Each one replaces the last: an old answer never fits a new question."""
    now = time.time()
    if photo_sha is None:  # same photo, asked again after the filament went in
        old = _load(path)
        photo_sha, now = old["photo"], old["at"]
    nonce = secrets.token_hex(16)
    with open(path, "w") as f:
        json.dump({"nonce": nonce, "photo": photo_sha, "md5": md5, "at": now}, f)
    return nonce


def pending(path):
    """The question still waiting for an answer, or None."""
    try:
        q = _load(path)
    except (OSError, ValueError):
        return None
    return q if q["nonce"] else None


def challenge(action, job_id, q):
    return hashlib.sha256("|".join(("v1", action, job_id, q["md5"], q["photo"], q["nonce"])).encode()).digest()


def _signed_by(line, data, signature):
    pem = "-----BEGIN PUBLIC KEY-----\n" + base64.encodebytes(b64(line)).decode() + "-----END PUBLIC KEY-----\n"
    with tempfile.TemporaryDirectory() as d:
        for name, content in (("pub", pem.encode()), ("sig", signature), ("data", data)):
            with open(os.path.join(d, name), "wb") as f:
                f.write(content)
        run = subprocess.run(["openssl", "dgst", "-sha256", "-verify", d + "/pub", "-signature", d + "/sig", d + "/data"],
                             capture_output=True)
    return run.returncode == 0


def check(path, job, kind):
    """Returns the approved action ("imprimir", "aquecer", "mesa:110") or raises Denied. Works once per question."""
    if not approvers():
        raise Denied("nenhum celular cadastrado no Raspberry para dar o ok")
    given = job.get("approval") or {}
    action = str(given.get("action") or "")
    q = pending(path)
    if not q:
        raise Denied("não há foto esperando ok neste pedido")
    if action.split(":")[0] != kind:
        raise Denied("o ok recebido não é para isto")
    if job.get("gcodeMd5") != q["md5"]:
        raise Denied("o arquivo mudou depois da foto")
    if not 0 <= time.time() - q["at"] <= MAX_AGE:
        raise Denied("a foto do ok ficou velha")
    try:
        auth, client, sig = (b64(given[k]) for k in ("authenticatorData", "clientDataJSON", "signature"))
        said = json.loads(client)
        ok = (said["type"] == "webauthn.get" and said["origin"] == "https://" + SITE
              and b64(said["challenge"]) == challenge(action, job["id"], q)
              and auth[:32] == hashlib.sha256(SITE.encode()).digest()
              and auth[32] & 5 == 5)  # person present and identified (Face ID or passcode)
    except (KeyError, ValueError, IndexError, TypeError, AttributeError):
        ok = False
    if not ok or not any(_signed_by(k, auth + hashlib.sha256(client).digest(), sig) for k in approvers()):
        raise Denied("o ok não tem a assinatura do Vitor para esta foto")
    with open(path, "w") as f:
        json.dump({**q, "nonce": None}, f)  # answered; the photo stays, to be asked about again once the nozzle is hot
    return action


if __name__ == "__main__":
    print("celulares cadastrados:", ", ".join(map(fingerprint, approvers())) or "nenhum (nada imprime até cadastrar)")
