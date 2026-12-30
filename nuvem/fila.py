#!/usr/bin/env python3
"""Fila de impressão (API privada do site 3D).

    fila.py enviar peca.gcode peca.stl --titulo "Suporte" --filamento fil-pla-branco --pasta GADGETS/Suporte
    fila.py ver [job-id]            estado; sem id, lista os pedidos
    fila.py foto job-id mesa.jpg    baixa a foto da mesa e mostra o bedKey dela
    fila.py nova-foto job-id        pede outra foto
    fila.py nova-foto job-id --mesa 110   liga a impressora, move a mesa para Y=110 e fotografa. SÓ sem ninguém mexendo nela
    fila.py ao-vivo print-id foto.jpg     última foto da impressão em andamento (print-id = printId de "ver")
    fila.py aquecer job-id          SÓ se a pessoa pedir: liga e aquece o bico para carregar o filamento (até 15 min)
    fila.py confirmar job-id bedKey SÓ depois de a pessoa ver essa foto e mandar imprimir
    fila.py cancelar job-id

A chave vem de VSOLLER_3D_API_KEY ou, na nuvem, é posta pelo proxy (segredo de rede do host da API)."""
import argparse
import gzip
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fatiar import check, grams  # noqa: E402

DARK = 20000  # bytes; as fotos dessa câmera têm 25 a 58 kB com luz e menos de 18 kB no escuro
API = os.environ.get("VSOLLER_3D_API_BASE", "https://api.3d.vsoller.com.br")


def api(path, method="GET", payload=None):
    req = urllib.request.Request(API + path, json.dumps(payload).encode() if payload is not None else None, method=method,
                                 headers={"Content-Type": "application/json",
                                          "x-api-key": os.environ.get("VSOLLER_3D_API_KEY", "placeholder")})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        sys.exit(f"API {exc.code}: {exc.read().decode(errors='replace')[:300]}")


def save_photo(url, path):
    with urllib.request.urlopen(url, timeout=60) as r, open(path, "wb") as f:
        data = r.read()
        f.write(data)
    if len(data) < DARK:
        print("ATENÇÃO: foto escura. Não serve para o ok nem para acompanhar: peça à pessoa para acender a luz.", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("enviar")
    p.add_argument("gcode")
    p.add_argument("modelo")
    p.add_argument("--titulo", required=True)
    p.add_argument("--descricao", default="")
    p.add_argument("--filamento", required=True, metavar="id", help="rolo a usar, de: filamentos.py listar")
    p.add_argument("--pasta", default="", help="onde guardar na pasta 3D do PC, ex.: GADGETS/Suporte")
    sub.add_parser("ver").add_argument("id", nargs="?")
    p = sub.add_parser("foto")
    p.add_argument("id")
    p.add_argument("saida")
    p = sub.add_parser("ao-vivo")
    p.add_argument("id")
    p.add_argument("saida")
    p = sub.add_parser("nova-foto")
    p.add_argument("id")
    p.add_argument("--mesa", type=int, choices=range(0, 221), metavar="Y", help="posição da mesa em mm, 0 a 220")
    sub.add_parser("aquecer").add_argument("id")
    p = sub.add_parser("confirmar")
    p.add_argument("id")
    p.add_argument("bedKey")
    sub.add_parser("cancelar").add_argument("id")
    a = ap.parse_args()

    if a.cmd == "enviar":
        spool = next((f for f in api("/filaments")["items"] if f["id"] == a.filamento and f["active"]), None)
        if not spool:
            sys.exit(f"filamento {a.filamento} não existe ou acabou; veja: filamentos.py listar")
        if {"PLA": "PETG", "PETG": "PLA"}[spool["material"]] in os.path.basename(a.gcode).upper():
            sys.exit(f"o gcode {os.path.basename(a.gcode)} não é de {spool['material']}: fatie de novo para esse filamento")
        facts, raw = check(a.gcode), {k: open(getattr(a, k), "rb").read() for k in ("gcode", "modelo")}
        need, left = grams(facts, spool["material"]), spool["remainingGrams"]
        job = api("/jobs", "POST", {
            "title": a.titulo, "description": a.descricao, "folder": a.pasta,
            "material": spool["material"], "color": spool["color"], "filamentId": spool["id"],
            "gcodeName": os.path.basename(a.gcode), "modelName": os.path.basename(a.modelo),
            "gcodeMd5": hashlib.md5(raw["gcode"]).hexdigest(), "modelMd5": hashlib.md5(raw["modelo"]).hexdigest(),
            "estimatedSeconds": facts["segundos"], "filamentGrams": need})
        for url, data in ((job["gcodeUploadUrl"], raw["gcode"]), (job["modelUploadUrl"], raw["modelo"])):
            req = urllib.request.Request(url, gzip.compress(data, 6), method="PUT", headers={"Content-Type": "application/gzip"})
            urllib.request.urlopen(req, timeout=300).close()
        api(f"/jobs/{job['id']}", "PATCH", {"status": "ready"})
        print(job["id"])
        print(f"filamento: {spool['material']} {spool['color']}, gasta {need} g; "
              + ("quantidade no rolo não informada" if left is None else f"restam {left} g no rolo"), file=sys.stderr)
        if left is not None and need > left * 0.95:
            print("ATENÇÃO: o rolo pode não chegar até o fim. Avise a pessoa antes de confirmar.", file=sys.stderr)
    elif a.cmd == "ver" and not a.id:
        for j in api("/jobs")["items"][-20:]:
            print(j["id"], j["status"], j["title"], j.get("error") or "")
    elif a.cmd == "ver":
        j = api(f"/jobs/{a.id}")
        print(json.dumps({k: v for k, v in j.items() if not k.endswith("Url")}, ensure_ascii=False, indent=1))
    elif a.cmd == "foto":
        j = api(f"/jobs/{a.id}")
        if not j.get("bedPhotoUrl"):
            sys.exit(f"ainda sem foto (estado: {j['status']})")
        save_photo(j["bedPhotoUrl"], a.saida)
        print(j["bedKey"])
    elif a.cmd == "ao-vivo":
        p = api(f"/prints/{a.id}")
        print(p["status"], f"{p.get('progressPercent') or 0}%", f"bico {p.get('nozzleTemp')}", f"mesa {p.get('bedTemp')}")
        if not p.get("photos"):
            sys.exit("ainda sem foto")
        save_photo("https://3d.vsoller.com.br/" + p["photos"][-1], a.saida)
    else:
        body = {"nova-foto": {"status": "ready", **({"note": f"mesa-y={a.mesa}"} if getattr(a, "mesa", None) is not None else {})}, "aquecer": {"status": "heat_requested"}, "cancelar": {"status": "cancelled"},
                "confirmar": {"status": "confirmed", "bedKey": getattr(a, "bedKey", None)}}[a.cmd]
        print(api(f"/jobs/{a.id}", "PATCH", body)["status"])


if __name__ == "__main__":
    main()
