#!/usr/bin/env python3
"""Imagem de estúdio de uma peça, no estilo do site: fundo transparente, sombra suave e a cor do filamento.

    pip install bpy pillow          # Blender como módulo do Python (mesma versão do Python do pacote)
    python nuvem/estudio.py peca.stl "#C62828" peca.webp
    python scripts/update_print.py upload <id> --kind thumb --file peca.webp

Leva uns 10 segundos. Sem esta imagem o site desenha uma versão mais simples no navegador.
"""
import math
import os
import sys
import tempfile

import bpy
from mathutils import Vector
from PIL import Image

SIZE, SAMPLES, MAX_FACES = 560, 20, 40000


def linear(hex_color: str) -> list[float]:
    h = hex_color.lstrip("#")
    channels = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]


def add(name, data):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def area_light(location, target, size, power):
    light = bpy.data.lights.new("light", "AREA")
    light.size, light.energy = size, power
    obj = add("light", light)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()


def load(stl: str):
    """Imports an STL with clean, light and smooth geometry."""
    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.wm.stl_import(filepath=os.path.abspath(stl))
    piece = bpy.context.selected_objects[0]
    bpy.context.view_layer.objects.active = piece
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.object.mode_set(mode="OBJECT")
    if len(piece.data.polygons) > MAX_FACES:
        mod = piece.modifiers.new("light", "DECIMATE")
        mod.ratio = MAX_FACES / len(piece.data.polygons)
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(32))
    return piece


def paint(piece, hex_color: str) -> None:
    plastic = bpy.data.materials.new("plastic")
    plastic.use_nodes = True
    shader = plastic.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*linear(hex_color), 1)
    shader.inputs["Roughness"].default_value = 0.42
    shader.inputs["Subsurface Weight"].default_value = 0.08
    shader.inputs["Subsurface Radius"].default_value = (0.05,) * 3
    piece.data.materials.clear()
    piece.data.materials.append(plastic)


def table(ambient: float) -> None:
    """The invisible table that catches the shadows, and the light that comes from everywhere."""
    bpy.ops.mesh.primitive_plane_add(size=40)
    bpy.context.object.is_shadow_catcher = True
    world = bpy.context.scene.world = bpy.data.worlds.new("world")
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    background.inputs[0].default_value = (1, 1, 1, 1)
    background.inputs[1].default_value = ambient


def shoot(out: str, width: int, height: int, samples: int) -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples, scene.cycles.use_denoising = samples, True
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = os.path.join(folder, "piece.png")
        bpy.ops.render.render(write_still=True)
        Image.open(scene.render.filepath).save(out, quality=86, method=6)


def render(parts: list[tuple[str, str]], out: str) -> None:
    """parts: (stl, color) of each piece, already in place when there is more than one."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    pieces = [load(stl) for stl, _ in parts]

    points = [v.co for piece in pieces for v in piece.data.vertices]
    low = Vector([min(p[k] for p in points) for k in range(3)])
    high = Vector([max(p[k] for p in points) for k in range(3)])
    scale, middle = 2 / (high - low).length, (low + high) / 2
    for piece, (_, hex_color) in zip(pieces, parts):
        piece.scale = (scale,) * 3
        piece.location = (-middle.x * scale, -middle.y * scale, -low.z * scale)
        paint(piece, hex_color)
    target = Vector((0, 0, (high.z - low.z) * scale / 2))

    white = any(min(linear(hex_color)) > 0.6 for _, hex_color in parts)
    table(0.34 if white else 0.42)
    area_light((-3.2, -1.2, 4.2), target, 2.2, 135 if white else 210)
    area_light((3.5, -3, 2), target, 3, 40)
    area_light((1.5, 3.5, 2.5), target, 1.5, 70)

    lens = bpy.data.cameras.new("camera")
    lens.lens = 85
    camera = bpy.context.scene.camera = add("camera", lens)
    up, around = math.radians(24), math.radians(-58)
    direction = Vector((math.cos(up) * math.cos(around), math.cos(up) * math.sin(around), math.sin(up)))
    camera.location = target + direction * 6.1
    camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    shoot(out, SIZE, SIZE, SAMPLES)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    render([(sys.argv[1], sys.argv[2])], sys.argv[3])
