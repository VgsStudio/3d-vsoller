#!/usr/bin/env python3
"""Junta no site as peças que se encaixam: urso e gorro, caixa e tampa. Roda sozinho, de hora em hora, no GitHub
(.github/workflows/conjuntos.yml), sem ninguém decidir nada.

    python nuvem/conjuntos.py --pendentes        # quantas peças novas faltam comparar (só a biblioteca padrão)
    python nuvem/conjuntos.py --pasta /tmp/x     # calcula e guarda ali, sem publicar
    python nuvem/conjuntos.py                    # compara as peças novas com as outras e publica os conjuntos
    python nuvem/conjuntos.py --separar set-abc  # este par não existe: some do site e não volta

Duas peças formam um conjunto quando a forma prova o encaixe (encaixes.py) e elas têm algo em comum: saíram juntas na
mesma mesa, têm uma palavra do nome em comum, ou ficaram prontas com até dois dias de diferença (aí o encaixe tem de
ser perfeito). Sem encaixe na forma, só vale o nome: "X Base" recebe em cima o outro "X".
Precisa de: pip install trimesh scipy shapely networkx embreex fast_simplification bpy pillow
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

API = os.environ.get("VSOLLER_3D_API_BASE", "https://api.3d.vsoller.com.br")
SITE = "https://3d.vsoller.com.br"
CLOSE = 2 * 24 * 3600
NOISE = set("pla petg branco preto cinza vermelho amarelo de da do e em com para sem o a lote mm retomada reimpressao tentativa copia versao leva print".split())
TRIAL = {"teste", "test", "benchmark", "reteste", "validacao"}
BASES = {"base", "pedestal", "peanha"}


# ---------- site ----------
def get(path):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as res:
        return json.load(res)


def send(method, path, body):
    key = os.environ.get("VSOLLER_3D_API_KEY", "injected-by-the-network")  # in the cloud session the proxy fills it in
    headers = {"Content-Type": "application/json", "x-api-key": key}
    req = urllib.request.Request(f"{API}{path}", json.dumps(body).encode(), headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def upload(owner, kind, path, content_type):
    made = send("POST", f"/prints/{owner}/upload-url", {"kind": kind, "filename": os.path.basename(path), "contentType": content_type})
    with open(path, "rb") as f:
        req = urllib.request.Request(made["uploadUrl"], f.read(), {"Content-Type": content_type}, method="PUT")
    urllib.request.urlopen(req, timeout=120).close()
    return made["key"]


# ---------- names and dates ----------
def words(title):
    plain = unicodedata.normalize("NFD", title).encode("ascii", "ignore").decode().lower()
    return [w for w in re.findall(r"[a-z0-9.]+", plain) if w not in NOISE and not re.fullmatch(r"[lvx]?[\d.]+(mm)?", w)]


def finished(p):
    for k in ("finishedAt", "startedAt"):
        if p.get(k):
            return datetime.fromisoformat(p[k]).timestamp()
    return float(p.get("createdAt") or 0)


def usable(p):
    return p.get("category", "print") == "print" and p.get("status") == "completed" and str(p.get("stlKey") or "").lower().endswith(".stl")


def is_trial(p):
    return bool(TRIAL & set(words(p["title"])))


def related(p, q):
    """How much two prints have to do with each other. 0 = not worth comparing."""
    if p["id"] == q["id"]:
        return 100
    shared = len(set(words(p["title"])) & set(words(q["title"])))
    return shared or (0.5 if abs(finished(p) - finished(q)) < CLOSE else 0)


def stands_on(top, base):
    """"X Base" is for the other "X", with every word of X: "Caixa ESP32 Base" is not for a "Caixinha (caixa e tampa)"."""
    mine, own = set(words(top["title"])), set(words(base["title"]))
    return bool(own & BASES) and not mine & BASES and bool(own - BASES) and own - BASES <= mine


def name(prints):
    """"Golden Jacket Base" + "Golden Jacket Jaqueta" = "Golden Jacket"; "Urso X3 Leve" + "Gorro X3 Leve" = "Urso e gorro"."""
    if len(prints) == 1:
        return prints[0]["title"]
    lists = [[w.strip("(),") for w in p["title"].split() if words(w)] for p in prints]
    same = []
    for group in zip(*lists):
        if len({w.lower() for w in group}) > 1:
            break
        same.append(group[0])
    if same:
        return " ".join(same)
    shared = set.intersection(*(set(words(p["title"])) for p in prints))
    own = [" ".join(w for w in one if not set(words(w)) & shared) or " ".join(one) for one in lists]
    own = own[:1] + [o[:1].lower() + o[1:] for o in own[1:]]
    return own[0] if len(own) == 1 else ", ".join(own[:-1]) + " e " + own[-1]


# ---------- putting together ----------
def download(p, folder):
    path = os.path.join(folder, p["stlKey"].replace("/", "_"))
    if not os.path.exists(path):
        subprocess.run(["curl", "-sSf", "--retry", "3", "-o", path, f"{SITE}/{p['stlKey']}"], check=True)
    return path


def load(path):
    import encaixes

    return path, encaixes.pieces(path)


def compare(job):
    """Which piece of one file goes on which piece of the other. The one that stays on the table: the joint looks up,
    and it is the bigger piece."""
    import encaixes

    path_a, mine, path_b, others = job
    out, cache = {}, {}
    for i, a in enumerate(mine):
        for j, b in enumerate(others):
            if path_a == path_b and j <= i:
                continue
            ways = [(encaixes.fit(a, b, cache), False), (encaixes.fit(b, a, cache), True)]
            ways = [(f.out[2] > 0.3, (b if swap else a).mesh.convex_hull.volume, swap, f) for f, swap in ways if f]
            if ways:
                out[i, j] = max(ways, key=lambda w: w[:2])[2:]
    return (path_a, path_b), out


def joints(prints, new, folder):
    """Every pair that fits, best first: (joint in the shape, how related, how far apart in time, base, piece on it, fit)."""
    import encaixes

    pairs = [(p, q) for n, p in enumerate(prints) for q in prints[n:] if related(p, q) and {p["id"], q["id"]} & new]
    path = {p["id"]: download(p, folder) for pair in pairs for p in pair}
    with ProcessPoolExecutor() as pool:
        models = dict(pool.map(load, sorted(set(path.values()))))
        todo = {(path[p["id"]], path[q["id"]]) for p, q in pairs if p is q or path[p["id"]] != path[q["id"]]}
        known = dict(pool.map(compare, [(a, models[a], b, models[b]) for a, b in sorted(todo)]))

    found = []
    for p, q in pairs:
        fits = dict(known.get((path[p["id"]], path[q["id"]]), {}))
        if p is not q:
            for x, y, swap in ((p, q, False), (q, p, True)):
                if stands_on(y, x):
                    for i, a in enumerate(models[path[p["id"]]]):
                        for j, b in enumerate(models[path[q["id"]]]):
                            lying = (i, j) not in fits and encaixes.rest(*((b, a) if swap else (a, b)))
                            if lying:
                                fits[i, j] = (swap, lying)
        for (i, j), (swap, f) in fits.items():
            if related(p, q) < 1 and (f.hug < 0.95 or f.gap < 0.08):  # nothing but the shape speaks for this pair, so it has to speak louder
                continue
            one, two = ((q["id"], j), (p["id"], i)) if swap else ((p["id"], i), (q["id"], j))
            found.append((f.slot[0] != "top", related(p, q), -abs(finished(p) - finished(q)), one, two, f))
    return sorted(found, key=lambda t: t[:3], reverse=True), {i: models[f] for i, f in path.items()}


def assemble(found, models):
    """Each piece goes on one other and each slot takes one piece. Returns {root: [(piece, matrix, way out)]}."""
    import numpy as np

    parent, taken, root = {}, set(), {}

    def top(x):
        while x in parent:
            x = parent[x][0]
        return x

    def alike(x, y):
        one, two = (models[pid][i].mesh.extents for pid, i in (x, y))
        return abs(np.sort(one) - np.sort(two)).max() < 1

    together, holds = {}, {}
    for *_, a, b, f in found:
        mine, others = together.get(top(a), [a]), together.get(top(b), [b])
        if b in parent or (a, f.slot) in taken or top(a) == top(b) or any(alike(x, y) for x in mine for y in others):
            continue  # the slot is taken, or this would put two copies of a piece in the same set
        if f.slot[0] == "top" and holds.get(a, set()) - {b[0]}:
            continue  # this base already has its piece, proven by the shape
        if f.slot[0] != "top":
            holds.setdefault(a, set()).add(b[0])
        together[top(a)] = mine + others
        parent[b] = (a, f)
        taken.add((a, f.slot))
    for x in {n for b, (a, _) in parent.items() for n in (a, b)}:
        matrix, out, at = np.eye(4), np.zeros(3), x
        while at in parent:
            up, f = parent[at]
            out = f.matrix[:3, :3] @ out + f.out
            matrix = f.matrix @ matrix
            at = up
        root.setdefault(at, []).append((x, matrix, out))
    return {k: sorted(v, key=lambda part: (part[0] != k, part[0])) for k, v in root.items()}


def reopen(new, prints, sets):
    """The new prints, plus every set they could join: a lid that arrives later has to find the whole box again."""
    by_id = prints_by(prints)
    out = set(new)
    for s in sets:
        members = {part["printId"] for part in s.get("parts") or []} & set(by_id)
        if any(related(by_id[m], by_id[n]) for m in members for n in new):
            out |= members
    return out


def build(new_ids, prints, colors, folder):
    """The sets that the new prints are part of, with their files ready in the folder."""
    near = {p["id"] for p in prints for n in new_ids if related(p, prints_by(prints)[n])}
    found, models = joints([p for p in prints if p["id"] in near], new_ids, folder)
    by_id, sets = prints_by(prints), []
    for (root, _), parts in assemble(found, models).items():
        ids = list(dict.fromkeys(x[0] for x, _, _ in parts))
        files = []
        for (pid, i), matrix, out in parts:
            mesh = models[pid][i].mesh.copy()
            mesh.apply_transform(matrix)
            path = os.path.join(folder, f"set-{root}-{len(files)}.stl")
            mesh.export(path)
            files.append({"file": path, "printId": pid, "color": colors.get(by_id[pid].get("filamentId"), "#b7b1a6"), "out": [round(float(v), 3) for v in out]})
        sets.append({"id": f"set-{root}", "title": name([by_id[i] for i in ids]), "prints": ids, "parts": files,
                     "finishedAt": max((by_id[i].get("finishedAt") or "" for i in ids)) or None})
    return sets


def prints_by(prints):
    return {p["id"]: p for p in prints}


def publish(one, old, folder):
    import estudio

    thumb = os.path.join(folder, f"{one['id']}.webp")
    estudio.render([(p["file"], p["color"]) for p in one["parts"]], thumb)
    parts = [{"key": upload(one["id"], "preview", p["file"], "model/stl"), "printId": p["printId"], "out": p["out"]} for p in one["parts"]]
    body = {"title": one["title"], "parts": parts, "thumbKey": upload(one["id"], "thumb", thumb, "image/webp"), "finishedAt": one["finishedAt"]}
    if old:
        send("PATCH", f"/prints/{one['id']}", body)
    else:
        send("POST", "/prints", {**body, "id": one["id"], "category": "set", "status": "completed"})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pendentes", action="store_true")
    parser.add_argument("--separar", metavar="ID")
    parser.add_argument("--pasta")
    args = parser.parse_args()
    if args.separar:
        send("PATCH", f"/prints/{args.separar}", {"status": "cancelled"})
        return print("Separado.")

    items = get("/prints")["items"]
    prints = [p for p in items if usable(p) and not is_trial(p)]
    new = {p["id"] for p in prints if not p.get("setChecked")}
    if args.pendentes:
        return print(len(new))
    if not new:
        return print("Nenhuma peça nova.")
    colors = {f["id"]: f["hex"] for f in get("/filaments")["items"]}
    folder = args.pasta or tempfile.mkdtemp()
    os.makedirs(folder, exist_ok=True)
    old = {s["id"]: s for s in items if s.get("category") == "set"}
    active = reopen(new, prints, old.values())
    sets = build(active, prints, colors, folder)
    if args.pasta:
        with open(os.path.join(folder, "conjuntos.json"), "w", encoding="utf-8") as f:
            json.dump(sets, f, ensure_ascii=False, indent=1)
    for one in sets:
        before = old.get(one["id"])
        print(f"{one['title']}: {len(one['parts'])} peças de {', '.join(one['prints'])}")
        same = before and sorted(p["printId"] for p in before.get("parts") or []) == sorted(p["printId"] for p in one["parts"])
        if args.pasta or same or (before and before["status"] == "cancelled"):
            continue
        publish(one, before, folder)
    if not args.pasta:
        made, placed = {s["id"] for s in sets}, {i for s in sets for i in s["prints"]}
        for s in old.values():  # its pieces are in another set now
            if s["status"] != "cancelled" and s["id"] not in made and placed & {p["printId"] for p in s.get("parts") or []}:
                send("PATCH", f"/prints/{s['id']}", {"status": "cancelled"})
        for i in new:
            send("PATCH", f"/prints/{i}", {"setChecked": True})


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
