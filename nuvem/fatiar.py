#!/usr/bin/env python3
"""Fatia para a Ender 3 com a receita da casa (CuraEngine 5.7.1, mesmas opções dos slice_*.py da pasta 3D).

    python3 nuvem/fatiar.py peca.stl --material PLA -o peca_PLA.gcode
    python3 nuvem/fatiar.py peca.stl --material PETG --paredes 4 --infill 50 --suporte -s layer_height=0.12

G29 vem sempre depois do G28 (sem ele a malha da mesa é descartada). Recusa gcode que saia da mesa, passe das
temperaturas seguras ou venha sem nivelamento."""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.join(os.environ.get("CURA_DIR", "/opt/cura"), "squashfs-root")
RES = ROOT + "/share/cura/resources"
#          bico, mesa, mesa 1ª, ventoinha, paredes, topo/base, infill (1ª camada: bico + 5)
MATERIAL = {"PLA": (205, 60, 60, 100, 3, 5, 15), "PETG": (235, 75, 80, 50, 4, 6, 25)}
# CuraEngine não recalcula valores derivados: cada velocidade precisa ir explícita
SPEED = {
    "PLA": {"speed_print": 40, "speed_wall": 30, "speed_wall_0": 25, "speed_wall_x": 35, "speed_topbottom": 30,
            "speed_infill": 45, "speed_layer_0": 20, "speed_print_layer_0": 20, "speed_travel": 130},
    "PETG": {"speed_print": 40, "speed_wall": 40, "speed_wall_0": 40, "speed_wall_x": 40, "speed_topbottom": 40,
             "speed_infill": 40, "speed_layer_0": 20, "speed_print_layer_0": 20, "speed_travel": 130,
             "retraction_amount": 5},
}
MAX_NOZZLE, MAX_BED = 250, 85

START = """M140 S{bed}
M105
M190 S{bed}
M104 S{noz}
M105
M109 S{noz}
M82 ;absolute extrusion mode
M201 X500.00 Y500.00 Z100.00 E5000.00
M203 X500.00 Y500.00 Z10.00 E50.00
M204 P500.00 R1000.00 T500.00
M205 X8.00 Y8.00 Z0.40 E5.00
M220 S100
M221 S100
M851 Z-2.50 ;offset RAM only
G28 ;Home
G29 ;Auto bed leveling
M109 S{noz} ;Wait for hotend to recover from the G29 heater dip
G92 E0 ;Reset Extruder
G1 Z2.0 F3000 ;Move Z Axis up
G1 X10.1 Y20 Z0.28 F5000.0 ;Move to start position
G1 X10.1 Y200.0 Z0.28 F1500.0 E15 ;Draw the first line
G1 X10.4 Y200.0 Z0.28 F5000.0 ;Move to side a little
G1 X10.4 Y20 Z0.28 F1500.0 E30 ;Draw the second line
G92 E0 ;Reset Extruder
G1 Z2.0 F3000 ;Move Z Axis up"""
END = """G91 ;Relative positioning
G1 E-2 F2700 ;Retract a bit
G1 E-2 Z0.2 F2400 ;Retract and raise Z
G1 X5 Y5 F3000 ;Wipe out
G1 Z10 ;Raise Z more
G90 ;Absolute positioning
G1 X0 Y220 F3000 ;Present print
M106 S0 ;Turn-off fan
M104 S0 ;Turn-off hotend
M140 S0 ;Turn-off bed
M84 X Y E ;Disable all steppers but Z"""


def check(path):
    """Facts about the gcode, or SystemExit when it is not safe to print."""
    lo, hi, pos, layers, seconds, homed, leveled, e_prev, used, rel = [1e9] * 3, [-1e9] * 3, {}, 0, 0, False, False, 0.0, 0.0, False
    in_print, starts = False, 0
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith(";LAYER:"):
                in_print, layers = True, layers + 1
            elif line.startswith(";TIME_ELAPSED:"):
                seconds = float(line.split(":")[1])
            elif line.startswith("G28"):
                homed, leveled = True, False
                starts += 1
            elif line.startswith("G29"):
                leveled = homed
            elif line.startswith(("G90", "G91")):
                rel = line.startswith("G91")
                in_print = in_print and not rel  # the end gcode moves relative, then parks at Y235
            elif m := re.match(r"M10[49] .*?S([\d.]+)", line):
                if float(m[1]) > MAX_NOZZLE:
                    sys.exit(f"bico a {m[1]} °C passa do limite de {MAX_NOZZLE}")
            elif m := re.match(r"M1[49]0 .*?S([\d.]+)", line):
                if float(m[1]) > MAX_BED:
                    sys.exit(f"mesa a {m[1]} °C passa do limite de {MAX_BED}")
            elif line.startswith("G92"):
                e_prev = 0.0
            elif line.startswith(("G0", "G1")) and not rel:
                words = {w[0]: float(w[1:]) for w in re.findall(r"[XYZE]-?[\d.]+", line)}
                pos.update({k: v for k, v in words.items() if k != "E"})
                if "E" in words:
                    if in_print and words["E"] > e_prev and len(pos) == 3:
                        for i, axis in enumerate("XYZ"):
                            lo[i], hi[i] = min(lo[i], pos[axis]), max(hi[i], pos[axis])
                        if not leveled:
                            sys.exit("gcode extruda sem G29 depois do G28")
                    used += words["E"] - e_prev
                    e_prev = words["E"]
    if not layers or hi[2] < 0:
        sys.exit("gcode vazio: nenhuma camada extrudada")
    if lo[0] < 0 or lo[1] < 0 or hi[0] > 220 or hi[1] > 220 or hi[2] > 250:
        sys.exit(f"a peça sai da mesa: X {lo[0]:.0f}-{hi[0]:.0f}, Y {lo[1]:.0f}-{hi[1]:.0f}, Z até {hi[2]:.0f} mm")
    if starts != 1:
        sys.exit(f"G-code inicial aparece {starts} vezes")
    return {"camadas": layers, "segundos": int(seconds), "mm": used, "tamanho": [round(h - l, 1) for l, h in zip(lo, hi)]}


def grams(facts, material):
    return round(facts["mm"] * 3.14159 * 0.875**2 / 1000 * (1.27 if material == "PETG" else 1.24), 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("modelo")
    ap.add_argument("--material", choices=MATERIAL, default="PLA")
    ap.add_argument("--bico", type=int, help="temperatura do bico, ex.: 210 para o PLA cinza (1ª camada: +5)")
    ap.add_argument("--paredes", type=int)
    ap.add_argument("--infill", type=int)
    ap.add_argument("--brim", type=float, default=0, metavar="mm", help="base arredondada ou pés finos: 4 a 6")
    ap.add_argument("--suporte", action="store_true")
    ap.add_argument("-s", action="append", default=[], metavar="opcao=valor", help="opção extra do Cura")
    ap.add_argument("-o", required=True, metavar="saida.gcode")
    a = ap.parse_args()
    noz, bed, bed0, fan, walls, skin, infill = MATERIAL[a.material]
    noz = a.bico or noz
    noz0 = noz + 5
    opts = {
        "layer_height": 0.2, "material_print_temperature": noz, "material_print_temperature_layer_0": noz0,
        "material_bed_temperature": bed, "material_bed_temperature_layer_0": bed0, "wall_line_count": a.paredes or walls,
        "infill_sparse_density": infill if a.infill is None else a.infill, "infill_pattern": "gyroid", "top_layers": skin, "bottom_layers": skin,
        "adhesion_type": "brim" if a.brim else "none", "brim_width": a.brim, "brim_line_count": round(a.brim / 0.4), "cool_fan_speed": fan, "cool_fan_speed_max": fan, "cool_fan_speed_min": fan,
        "cool_fan_full_layer": 3, "cool_min_layer_time": 10, "cool_min_speed": 10, "cool_min_temperature": noz,
        "material_initial_print_temperature": noz, "material_final_print_temperature": noz,
        "machine_start_gcode": START.format(noz=noz0, bed=bed0), "machine_end_gcode": END,
        "roofing_layer_count": 0, "roofing_extruder_nr": -1, "meshfix_maximum_resolution": 0.8, **SPEED[a.material],
    }
    if a.suporte:
        opts.update(support_enable="true", support_structure="tree", support_type="everywhere", support_angle=45,
                    support_top_distance=0.4, support_bottom_distance=0.1, support_xy_distance=0.9, min_wall_line_width=0.4)
    for extra in a.s:
        key, sep, value = extra.partition("=")
        if not sep or key.startswith("machine_"):
            sys.exit(f"opção inválida: {extra}")
        opts[key] = value
    # the AppImage's binary has a relative loader path, so it only runs through the system loader
    cmd = ["/lib64/ld-linux-x86-64.so.2", "--library-path", ROOT, ROOT + "/CuraEngine", "slice",
           "-d", f"{RES}/definitions;{RES}/extruders", "-j", RES + "/definitions/creality_ender3.def.json"]
    for k, v in opts.items():
        cmd += ["-s", f"{k}={v}"]
    cmd += ["-e0", "-j", RES + "/extruders/creality_base_extruder_0.def.json", "-l", a.modelo,
            "-s", "center_object=true", "-s", "mesh_position_x=-7.5", "-s", "mesh_position_y=-7.5", "-o", a.o]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode or not os.path.isfile(a.o):
        sys.exit(f"CuraEngine falhou ({run.returncode}):\n{run.stderr[-1500:]}")
    facts = check(a.o)
    h, m = divmod(facts["segundos"] // 60, 60)
    x, y, z = facts["tamanho"]
    print(f"{a.o}: {h}h{m:02d} no fatiador (na prática, 1,2 a 2x), {grams(facts, a.material)} g de {a.material}, {facts['camadas']} camadas, {x} x {y} x {z} mm")


if __name__ == "__main__":
    main()
