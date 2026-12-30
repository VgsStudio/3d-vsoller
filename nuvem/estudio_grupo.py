#!/usr/bin/env python3
"""Cena do carrossel do topo do site: várias peças juntas na mesma mesa, no estilo de estudio.py.

    pip install bpy pillow
    python nuvem/estudio_grupo.py cena.json web/src/assets/cena.webp [largura]

cena.json é uma lista de peças, com caminhos a partir da pasta dele:
    {"stl": "urso.stl", "color": "#F2F2EE", "size": 2.3, "at": [0, 0], "turn": 20, "tilt": [0, 0], "lift": 0}
size: maior lado. at: esquerda/direita (de -4,5 a 4,5) e frente/fundo. turn: giro na mesa. tilt: tombar em X e Y.
Os modelos já impressos estão em https://3d.vsoller.com.br/<stlKey>. Use a cor em que a peça saiu de verdade.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageChops

from estudio import add, area_light, load, paint, shoot, table

WIDTH, RATIO, SAMPLES = 2000, 0.42, 48


def stand(item: dict, folder: str) -> None:
    piece = load(os.path.join(folder, item["stl"]))
    paint(piece, item["color"])
    tilt = [math.radians(a) for a in item.get("tilt", (0, 0))]
    turn = Matrix.Rotation(math.radians(item.get("turn", 0)), 4, "Z") @ Euler((*tilt, 0)).to_matrix().to_4x4()
    piece.data.transform(turn @ Matrix.Scale(item["size"] / max(piece.dimensions), 4))
    points = [v.co for v in piece.data.vertices]
    low = Vector([min(p[k] for p in points) for k in range(3)])
    high = Vector([max(p[k] for p in points) for k in range(3)])
    x, y = item["at"]
    piece.location = (x - (low.x + high.x) / 2, y - (low.y + high.y) / 2, item.get("lift", 0) - low.z)


def fade(path: str, left: bool = True, right: bool = True) -> None:
    """Fades the bottom and the sides into the page. Done here, not with a CSS mask, so the swipe has less to draw."""
    image = Image.open(path).convert("RGBA")
    w, h = image.size
    across = [min(1, x / (0.05 * w) if left else 1, (w - 1 - x) / (0.05 * w) if right else 1) for x in range(w)]
    down = [min(1, (h - 1 - y) / (0.14 * h)) for y in range(h)]
    sides, bottom = Image.new("L", (w, 1)), Image.new("L", (1, h))
    sides.putdata([round(255 * a) for a in across])
    bottom.putdata([round(255 * a) for a in down])
    mask = ImageChops.multiply(sides.resize((w, h)), bottom.resize((w, h)))
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    image.save(path, quality=90, method=6)


def render(scene_file: str, out: str, width: int) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with open(scene_file, encoding="utf-8") as f:
        items = json.load(f)
    for item in items:
        stand(item, os.path.dirname(os.path.abspath(scene_file)))
    table(0.36)
    area_light((-5.5, -2.5, 6.5), (0, 0, 0.8), 3.5, 440)
    area_light((6, -5, 4), (0, 0, 0.8), 5, 90)
    area_light((2.5, 6, 4.5), (0, 0, 0.8), 3, 170)

    lens = bpy.data.cameras.new("camera")
    lens.lens = 70
    camera = bpy.context.scene.camera = add("camera", lens)
    target, up = Vector((0, 0, 1.25)), math.radians(13)
    direction = Vector((0, -math.cos(up), math.sin(up)))
    camera.location = target + direction * 19.4
    camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    shoot(out, width, round(width * RATIO), SAMPLES if width >= WIDTH else 12)
    fade(out)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    render(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) == 4 else WIDTH)
