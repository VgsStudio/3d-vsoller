#!/usr/bin/env python3
"""Estoque de filamentos (o mesmo que aparece no site).

    filamentos.py listar                                  o que tem e quanto resta
    filamentos.py cadastrar PLA Verde "#2E8B57" --marca Voolt3D --cheio 1000 --gramas 1000
    filamentos.py pesar fil-pla-branco 640                gramas de filamento que restam
    filamentos.py pesar fil-pla-branco 840 --carretel 200 peso na balança, com o carretel vazio descontado
    filamentos.py preco fil-pla-branco 129                reais pagos no rolo (aparece no site)
    filamentos.py pouco fil-pla-cinza                     resta pouco, sem saber as gramas
    filamentos.py acabou fil-pla-branco

O gasto de cada impressão é descontado sozinho. --estimativa marca um valor que ninguém pesou."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fila import api  # noqa: E402


def show(f):
    left = ("resta pouco" if f.get("low") else "quantidade não informada") if f["remainingGrams"] is None else \
        f"{f['remainingGrams']:.0f} g{' (estimativa)' if f['estimated'] else ''}"
    print(f"{f['id']}: {f['material']} {f['color']} {f['brand']}".rstrip(), "-", left if f["active"] else "acabou")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listar")
    p = sub.add_parser("cadastrar")
    for name in ("material", "cor", "hex"):
        p.add_argument(name)
    p.add_argument("--marca")
    p.add_argument("--cheio", type=float, help="gramas do rolo novo")
    p.add_argument("--gramas", type=float, help="gramas que restam")
    p.add_argument("--nota")
    p.add_argument("--link", help="onde comprar")
    p.add_argument("--estimativa", action="store_true")
    p = sub.add_parser("pesar")
    p.add_argument("id")
    p.add_argument("gramas", type=float)
    p.add_argument("--carretel", type=float, default=0)
    p.add_argument("--estimativa", action="store_true")
    p = sub.add_parser("preco")
    p.add_argument("id")
    p.add_argument("reais", type=float)
    sub.add_parser("pouco").add_argument("id")
    sub.add_parser("acabou").add_argument("id")
    a = ap.parse_args()

    if a.cmd == "listar":
        for f in api("/filaments")["items"]:
            show(f)
    elif a.cmd == "cadastrar":
        show(api("/filaments", "POST", {"material": a.material, "color": a.cor, "hex": a.hex, "brand": a.marca, "note": a.nota,
                                        "spoolGrams": a.cheio, "measuredGrams": a.gramas, "buyUrl": a.link,
                                        "estimated": a.estimativa}))
    elif a.cmd == "pesar":
        show(api(f"/filaments/{a.id}", "PATCH", {"measuredGrams": a.gramas - a.carretel, "estimated": a.estimativa}))
    elif a.cmd == "preco":
        show(api(f"/filaments/{a.id}", "PATCH", {"price": a.reais}))
    elif a.cmd == "pouco":
        show(api(f"/filaments/{a.id}", "PATCH", {"low": True}))
    else:
        show(api(f"/filaments/{a.id}", "PATCH", {"active": False, "measuredGrams": 0}))


if __name__ == "__main__":
    main()
