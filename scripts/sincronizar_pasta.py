#!/usr/bin/env python3
"""Roda no PC ao entrar no Windows: baixa para a pasta 3D o que foi impresso pela fila (modelo e gcode).

    python sincronizar_pasta.py "C:\\Users\\...\\Documents\\3D"

Só cria arquivos: nunca apaga nem sobrescreve. Chave em VSOLLER_3D_API_KEY ou em infra/.env (ADMIN_API_KEY)."""
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.request

API = os.environ.get("VSOLLER_3D_API_BASE", "https://api.3d.vsoller.com.br")
ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "infra", ".env")


def key():
    if os.environ.get("VSOLLER_3D_API_KEY"):
        return os.environ["VSOLLER_3D_API_KEY"]
    with open(ENV, encoding="utf-8") as f:
        return next(l.split("=", 1)[1].strip().strip('"') for l in f if l.startswith("ADMIN_API_KEY="))


def api(path, method="GET", payload=None):
    req = urllib.request.Request(API + path, json.dumps(payload).encode() if payload is not None else None, method=method,
                                 headers={"Content-Type": "application/json", "x-api-key": key()})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def target(root, job):
    """Folder inside root for the job; parts that could climb out of it are dropped."""
    clean = lambda s: re.sub(r'[<>:"|?*\x00-\x1f]', "", s).strip(" .")  # noqa: E731
    parts = [clean(p) for p in re.split(r"[\\/]+", job.get("folder") or "")]
    return os.path.join(root, *([p for p in parts if p] or ["PELO_CELULAR", clean(job["title"]) or job["id"]]))


def save(url, path, md5):
    if os.path.exists(path):
        with open(path, "rb") as f:
            if hashlib.md5(f.read()).hexdigest() == md5:
                return
        base, ext = os.path.splitext(path)
        path = f"{base}_{md5[:6]}{ext}"
        if os.path.exists(path):
            return
    with urllib.request.urlopen(url, timeout=300) as r:
        data = gzip.decompress(r.read())
    if hashlib.md5(data).hexdigest() != md5:
        raise ValueError(f"md5 diferente: {path}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    print("baixado", path)


def sync(root):
    if not os.path.isdir(root):
        sys.exit(f"pasta não existe: {root}")
    for item in api("/jobs")["items"]:
        if item["status"] != "started" or item.get("syncedAt"):
            continue
        job = api(f"/jobs/{item['id']}")
        folder = target(root, job)
        save(job["modelUrl"], os.path.join(folder, "files", job["modelName"]), job["modelMd5"])
        save(job["gcodeUrl"], os.path.join(folder, "gcode", job["gcodeName"]), job["gcodeMd5"])
        api(f"/jobs/{job['id']}", "PATCH", {"syncedAt": int(time.time())})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for attempt in range(5):  # right after logon the Wi-Fi may not be up yet
        try:
            sync(sys.argv[1])
            break
        except OSError as exc:
            print("sem rede?", exc)
            time.sleep(60)
