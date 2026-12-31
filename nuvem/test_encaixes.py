"""python nuvem/test_encaixes.py (made-up shapes; no network). With --imagem it also renders one, to check the Blender setup."""
import os
import sys
import tempfile

import numpy as np
import trimesh
from shapely.geometry import Point, box

import conjuntos
import encaixes

extrude = trimesh.creation.extrude_polygon
FOLDER = tempfile.mkdtemp()


def solid(shape, height, z=0.0):
    mesh = extrude(shape, height)
    mesh.apply_translation([0, 0, z])
    return mesh


def save(name, *solids, cut=()):
    mesh = trimesh.boolean.union(solids, engine="manifold")
    if cut:
        mesh = trimesh.boolean.difference([mesh, *cut], engine="manifold")
    path = os.path.join(FOLDER, name + ".stl")
    mesh.export(path)
    return path


outer = box(-20, -15, 20, 15).buffer(3)
tub = save("tub", solid(outer, 20), cut=[solid(outer.buffer(-2), 30, 2)])
lid = save("lid", solid(outer.buffer(-2.3), 4), solid(outer, 2))  # printed upside down is the same: the plug points up
stand = save("stand", solid(box(-15, -15, 15, 15), 5), solid(Point(4, 0).buffer(4), 6, 5))
hat = save("hat", solid(Point(30, 0).buffer(10), 12), cut=[solid(Point(30, 0).buffer(4.25), 6.5, -0.01)])
plate = save("plate", solid(box(0, 0, 40, 25), 3))
other = save("other", solid(box(0, 0, 40, 25.3), 5))
big_peg = save("big_peg", solid(box(-15, -15, 15, 15), 5), solid(Point(4, 0).buffer(6), 6, 5))
one = {n: encaixes.pieces(p)[0] for n, p in dict(tub=tub, lid=lid, stand=stand, hat=hat, plate=plate, other=other, big_peg=big_peg).items()}

fit = encaixes.fit(one["tub"], one["lid"])
assert fit and abs(fit.matrix[2, 2] + 1) < 1e-6, fit  # turned over, plug down
placed = trimesh.transform_points(one["lid"].mesh.vertices, fit.matrix)
assert abs(placed[:, 2].max() - 22) < 0.3 and abs(placed[:, 2].min() - 18) < 0.3, placed[:, 2]

fit = encaixes.fit(one["stand"], one["hat"])
assert fit and np.allclose(fit.matrix @ [30, 0, 6.5, 1], [4, 0, 11.5, 1], atol=0.6), fit  # over the peg, wherever it was printed

assert not encaixes.fit(one["plate"], one["other"])  # lying flat on each other is not a joint
assert not encaixes.fit(one["plate"], one["plate"])
assert not encaixes.fit(one["big_peg"], one["hat"])  # the peg is too wide for the hole


def item(i, title, path, day):
    return {"id": i, "title": title, "status": "completed", "stlKey": path, "filamentId": None, "finishedAt": f"2026-12-{day:02d}T10:00:00Z", "createdAt": 0}


if __name__ == "__main__":
    assert conjuntos.words("Urso X3 Leve Pla Branco Retomada L106") == ["urso", "leve"]
    a, b = {"title": "Golden Jacket Base Pla Preto", "id": "a"}, {"title": "Golden Jacket Jaqueta E Placa Pla Amarelo", "id": "b"}
    assert conjuntos.name([a, b]) == "Golden Jacket"
    assert conjuntos.name([{"title": "Urso X3 Leve Pla Branco"}, {"title": "Gorro X3 Leve Pla Vermelho"}]) == "Urso e gorro"

    box_base = {"title": "Caixa Esp32 Base Pla Cinza"}
    assert conjuntos.stands_on(b, a) and not conjuntos.stands_on(a, b)
    assert not conjuntos.stands_on({"title": "Caixinha coração para joias (caixa, tampa e coração)"}, box_base)

    conjuntos.download = lambda p, folder: p["stlKey"]
    prints = [item("t1", "Caixa Pote", tub, 1), item("l1", "Caixa Tampa", lid, 2), item("t2", "Caixa Pote", tub, 20), item("l2", "Caixa Tampa", lid, 21),
              item("s", "Pino", stand, 10), item("h", "Chapeu", hat, 25), item("p", "Caixa Placa", plate, 2),
              item("jb", "Jaqueta Base", other, 5), item("j", "Jaqueta", hat, 6)]
    sets = conjuntos.build({p["id"] for p in prints}, prints, {}, FOLDER)
    # each lid on the box of its time; the hat fits the peg, but nothing relates two prints two weeks apart
    assert sorted((s["id"], s["prints"]) for s in sets) == [("set-jb", ["jb", "j"]), ("set-t1", ["t1", "l1"]), ("set-t2", ["t2", "l2"])], sets
    # a lid that comes later: the box is looked at again, with everything it already has
    old = [{"parts": [{"printId": "t1"}, {"printId": "p"}]}]
    assert conjuntos.reopen({"l1"}, prints, old) == {"l1", "t1", "p"}
    if "--imagem" in sys.argv:
        import estudio

        out = os.path.join(FOLDER, "x.webp")
        estudio.render([(p["file"], p["color"]) for p in sets[0]["parts"]], out)
        assert os.path.getsize(out) > 2000
    print("ok")
