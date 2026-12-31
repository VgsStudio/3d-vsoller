#!/usr/bin/env python3
"""Descobre, só pela forma, se duas peças impressas se encaixam e em que posição.

    pip install trimesh scipy shapely networkx embreex fast_simplification
    python nuvem/encaixes.py urso.stl gorro.stl

Procura contornos que casam: pino e furo, tampa e rebaixo, plaquinha curva e canal. Depois "solta" uma peça sobre a
outra até encostar e só aceita se elas entrarem uma na outra. Encostar plano com plano não prova nada: qualquer peça
faz isso com qualquer base. Quem usa este arquivo para montar os conjuntos do site é conjuntos.py.
"""
import sys
from dataclasses import dataclass, field

import networkx as nx
import numpy as np
import shapely
import trimesh
from scipy.ndimage import affine_transform, maximum_filter, minimum_filter
from shapely.affinity import rotate, translate
from shapely.geometry import LineString, MultiPoint, Polygon
from shapely.ops import polygonize

MAX_FACES = 40000
CELL = 0.3  # mm, grid of the drop test
MAX_GAP = 0.65  # mm of clearance on each side of a printed fit
MIN_DEPTH = 1.0  # mm one piece has to go into the other
MIN_HUG = 0.5  # share of the outline with walls side by side
MIN_LOOP = 12  # mm2, smaller outlines are details, not joints


@dataclass
class Loop:
    """A flat outline: the end of a peg, the bottom of a hole, the edge of a lid."""
    normal: np.ndarray
    height: float  # along the normal
    shape: Polygon  # in the plane, as seen by `frame`
    frame: np.ndarray


@dataclass
class Curve:
    """A patch of a vertical cylinder: a curved plate, or the channel it goes into."""
    center: np.ndarray
    radius: float
    outward: bool
    middle: float  # angle
    span: float
    low: float
    high: float


@dataclass
class Piece:
    mesh: trimesh.Trimesh
    loops: list = field(default_factory=list)
    curves: list = field(default_factory=list)


@dataclass
class Fit:
    matrix: np.ndarray  # puts the second piece in place, in the coordinates of the first
    out: np.ndarray  # the way it comes out
    depth: float
    gap: float
    slot: tuple  # where on the first piece: one slot holds one piece
    hug: float = 1.0  # how much of the outline is held by the other piece
    touch: float = 1.0


def basis(normal):
    """Axes x, y, normal. For a flat top or bottom, x stays x, so "no turn" means "as printed"."""
    axis = np.array([1.0, 0, 0]) if abs(normal[0]) < 0.9 else np.array([0, 1.0, 0])
    x = axis - normal * (axis @ normal)
    x /= np.linalg.norm(x)
    return np.c_[x, np.cross(normal, x), normal]


def find_loops(mesh):
    areas, normals, origins = mesh.facets_area, mesh.facets_normal, mesh.facets_origin
    big = [i for i in np.argsort(-areas)[:400] if areas[i] > 0.5]
    loops, used = [], set()
    for i in big:
        if i in used:
            continue
        same = [j for j in big if j not in used and normals[j] @ normals[i] > 0.9998 and abs((origins[j] - origins[i]) @ normals[i]) < 0.03]
        used.update(same)
        if areas[same].sum() < MIN_LOOP:
            continue
        frame = basis(normals[i])
        faces = mesh.faces[np.concatenate([mesh.facets[j] for j in same])]
        edges, count = np.unique(np.sort(faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), 1), axis=0, return_counts=True)
        flat = mesh.vertices @ frame
        # an outline with a hole counts twice: its outer edge and, as a ring of its own, the hole
        shapes = [Polygon(r.exterior) for r in polygonize([LineString(flat[e][:, :2]) for e in edges[count == 1]])]
        whole = MultiPoint(flat[np.unique(faces)][:, :2]).convex_hull
        if all(abs(p.area - whole.area) > 0.02 * whole.area for p in shapes):
            shapes.append(whole)  # a rim cut by a plug hole or by clips is still a rim
        loops += [Loop(normals[i], float(flat[faces[0][0]][2]), p, frame) for p in shapes if p.area >= MIN_LOOP]
    loops = sorted(loops, key=lambda p: -p.shape.area)[:24]
    for normal in np.r_[np.eye(3), -np.eye(3)]:  # the whole piece seen from each side: a card in a slot, with beveled edges
        frame = basis(normal)
        flat = mesh.vertices @ frame
        side = Loop(normal, float(flat[:, 2].max()), MultiPoint(flat[:, :2]).convex_hull, frame)
        if not any(p.normal @ normal > 0.9998 and abs(p.height - side.height) < 0.03 and abs(p.shape.area - side.shape.area) < 0.02 * side.shape.area for p in loops):
            loops.append(side)
    return loops


def find_curves(mesh):
    wall = abs(mesh.face_normals[:, 2]) < 0.02
    pairs = mesh.face_adjacency[(mesh.face_adjacency_angles < np.radians(12)) & wall[mesh.face_adjacency].all(1)]
    out = []
    for faces in trimesh.graph.connected_components(pairs, min_len=12):
        points = mesh.vertices[np.unique(mesh.faces[faces])]
        a = np.c_[points[:, :2], np.ones(len(points))]
        (x, y, c), *_ = np.linalg.lstsq(a, (points[:, :2] ** 2).sum(1), rcond=None)
        center = np.array([x, y]) / 2
        radius = np.sqrt(max(c + center @ center, 0))
        away = points[:, :2] - center
        if not 4 < radius < 150 or abs(np.linalg.norm(away, axis=1) - radius).max() > 0.1:
            continue
        angle = np.sort(np.arctan2(away[:, 1], away[:, 0]))
        holes = np.diff(np.r_[angle, angle[0] + 2 * np.pi])
        k = holes.argmax()
        span = 2 * np.pi - holes[k]
        if span > 5.5 or span * radius < 6:  # a full turn says nothing about where the piece goes
            continue
        middle = angle[(k + 1) % len(angle)] + span / 2
        spokes = mesh.triangles_center[faces][:, :2] - center
        outward = (spokes * mesh.face_normals[faces][:, :2]).sum() > 0
        out.append(Curve(center, radius, outward, middle, span, points[:, 2].min(), points[:, 2].max()))
    return out


def pieces(path):
    """The different pieces of a plate. Copies of the same piece count once."""
    mesh = trimesh.load(path, force="mesh")
    parts = mesh.split(only_watertight=False)
    hulls = [MultiPoint(p.vertices[:, :2]).convex_hull for p in parts]
    order = sorted(range(len(parts)), key=lambda i: hulls[i].bounds[0])
    graph = nx.Graph()
    graph.add_nodes_from(order)
    for n, i in enumerate(order):  # shells that overlap on the bed are one piece
        for j in order[n + 1:]:
            if hulls[j].bounds[0] > hulls[i].bounds[2]:
                break
            if hulls[i].intersects(hulls[j]):
                graph.add_edge(i, j)
    out, seen = [], []
    for group in nx.connected_components(graph):
        one = trimesh.util.concatenate([parts[i] for i in group])
        key = np.r_[one.extents, one.area ** 0.5]
        if any(np.allclose(key, k, atol=0.05) for k in seen) or one.extents.max() < 3:
            continue
        seen.append(key)
        loops, curves = find_loops(one), find_curves(one)  # read from the original: the light mesh below has no flat faces left
        if len(one.faces) > MAX_FACES:
            one = one.simplify_quadric_decimation(face_count=MAX_FACES)
        out.append(Piece(one, loops, curves))
    return sorted(out, key=lambda p: -p.mesh.area)


def ring(shape, steps=180):
    """Distance from the center to the edge, all the way around."""
    points = shapely.get_coordinates(shapely.line_interpolate_point(shape.exterior, np.linspace(0, 1, 720, endpoint=False), normalized=True))
    points -= np.array(shape.centroid.coords[0])
    angle = np.arctan2(points[:, 1], points[:, 0])
    order = np.argsort(angle)
    return np.interp(np.linspace(-np.pi, np.pi, steps, endpoint=False), angle[order], np.linalg.norm(points[order], axis=1), period=2 * np.pi)


def turns(hole, peg):
    """Angles that put one outline inside the other, and the clearance left. Both already seen from the same side."""
    gap = (hole.area - peg.area) / ((hole.length + peg.length) / 2)
    if not -0.05 <= gap <= MAX_GAP or abs(hole.length - peg.length) > 0.12 * hole.length + 8 * MAX_GAP:
        return [], gap
    a, b = ring(hole), ring(peg)
    if np.ptp(a) < 0.03 * a.mean() + 0.1:  # round: any angle will do, the drop test picks
        return list(range(0, 360, 5)), gap
    misfit = np.array([abs(a - np.roll(b, k) - (a.mean() - b.mean())).mean() for k in range(len(a))])
    good = [k for k in range(len(a)) if misfit[k] <= min(misfit[k - 1], misfit[(k + 1) % len(a)])]
    good = sorted(good, key=lambda k: misfit[k])[:8]
    out = []
    for k in good:
        angle = k * 360 / len(a)
        inside = translate(rotate(peg, angle, origin="centroid"), hole.centroid.x - peg.centroid.x, hole.centroid.y - peg.centroid.y)
        if inside.symmetric_difference(hole).area < (gap + 0.25) * hole.length:
            out.append(angle)
    return out, gap


def skyline(mesh, frame, center, half, below):
    """Height map of the side that faces the other piece, on a square around the joint."""
    n = int(half / CELL)
    grid = np.arange(-n, n + 1) * CELL + 1e-4
    x, y = np.meshgrid(grid, grid, indexing="ij")
    flat = mesh.vertices @ frame
    far = (flat[:, 2].min() - 1) if below else (flat[:, 2].max() + 1)
    start = np.c_[x.ravel() + center[0], y.ravel() + center[1], np.full(x.size, far)] @ frame.T
    way = np.tile(frame[:, 2] * (1 if below else -1), (len(start), 1))
    where, ray, _ = mesh.ray.intersects_location(start, way, multiple_hits=False)
    out = np.full(x.size, np.nan)
    out[ray] = where @ frame[:, 2]
    return out.reshape(x.shape)


def spin(sky, angle):
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    m = np.array([[c, s], [-s, c]])  # output cell -> input cell
    mid = (np.array(sky.shape) - 1) / 2
    return affine_transform(np.nan_to_num(sky, nan=1e6), m, mid - m @ mid, order=0, cval=1e6)


def drop(floor, roof, forgive):
    """Lets the second piece go over the first: how high it stops and how much of it touches."""
    both = ~np.isnan(floor) & (roof < 1e5)
    if both.sum() < 20:
        return None
    need = np.sort((floor - roof)[both])
    stop = need[-1 - int(forgive * len(need))]
    return stop, (need > stop - 0.3).sum() * CELL**2


def interlock(floor, roof, stop):
    """Cells where a wall of one piece stands beside a wall of the other, at least MIN_DEPTH of it, and that depth."""
    near = 2 * int(np.ceil((MAX_GAP + CELL) / CELL)) + 1
    up = maximum_filter(np.nan_to_num(floor, nan=-1e6), near)
    down = minimum_filter(roof + stop, near)
    beside = up - down
    beside[(up < -1e5) | (down > 1e5)] = 0
    return beside


def spread(mesh, frame, center):
    return np.linalg.norm((mesh.vertices @ frame)[:, :2] - center, axis=1).max()


def fit_flat(a, b, cache):
    best = None
    for i, hole in enumerate(a.loops):
        if hole.normal[2] < -0.1:  # the first piece stands as it was printed; nothing hangs under it
            continue
        for j, peg in enumerate(b.loops):
            # b comes from above: its plane looks at the plane of a
            under = peg.frame * [1, -1, -1]
            seen = Polygon(np.array(peg.shape.exterior.coords) * [1, -1])
            for outer, inner in ((hole.shape, seen), (seen, hole.shape)):
                angles, gap = turns(outer, inner)
                if outer is seen:
                    angles = [-t for t in angles]
                if angles:
                    break
            if not angles:
                continue
            at, to = np.array(seen.centroid.coords[0]), np.array(hole.shape.centroid.coords[0])
            half = min(spread(a.mesh, hole.frame, to), spread(b.mesh, under, at)) + 1
            key = ("over", id(b), j, round(half / 5) * 5 + 5)
            if key not in cache:
                cache[key] = skyline(b.mesh, under, at, key[3], True)
            key_a = ("under", id(a), i, key[3])
            if key_a not in cache:
                cache[key_a] = skyline(a.mesh, hole.frame, to, key[3], False)
            if len(angles) > 8:  # round: try every angle on a coarse grid, then look closely at the ones that go deepest
                low, high = cache[key_a][::3, ::3], cache[key][::3, ::3]
                tries = [(drop(low, spin(high, t), 0.015) or (np.inf, 0), t) for t in angles]
                angles = [t for _, t in sorted(tries, key=lambda x: (round(x[0][0], 1), -x[0][1]))[:6]]
            for angle in angles:
                roof = spin(cache[key], angle)
                small = min(hole.shape.area, seen.area)
                # grid cells on the edge of a snug wall collide by a hair; a clip that has to bend collides a bit more
                for forgive in (0.015, 0.08):
                    rise, touch = drop(cache[key_a], roof, forgive) or (np.inf, 0)
                    # the two outlines have to end up at about the same height, or the match was a coincidence
                    if -0.4 <= rise - peg.height - hole.height <= 1.2 and touch >= 0.1 * small:
                        break
                else:
                    continue
                beside = interlock(cache[key_a], roof, rise)
                # walk around the outline: how much of it has the walls of both pieces side by side
                walk = shapely.get_coordinates(shapely.line_interpolate_point(hole.shape.exterior, np.linspace(0, 1, 200, endpoint=False), normalized=True)) - to
                # (a lid that covers the whole box has its clips inside the wall, a few mm in from the outline)
                reach = 2 * int(min(4, 0.1 * small**0.5) / CELL) + 1
                held = maximum_filter(beside, reach)[tuple((np.rint(walk / CELL).astype(int) + beside.shape[0] // 2).clip(0, beside.shape[0] - 1).T)] > MIN_DEPTH
                hug = held.mean()
                if hug < MIN_HUG:
                    continue
                depth = np.median(beside[beside > MIN_DEPTH])
                score = (forgive < 0.05, round(hug, 1), round(depth) + small / 200, touch - 0.01 * abs((angle + 180) % 360 - 180))
                if best is None or score > best[0]:
                    turn = trimesh.transformations.rotation_matrix(np.radians(angle), [0, 0, 1])
                    m1, m2 = np.eye(4), np.eye(4)
                    m1[:3, :3] = under.T
                    m1[:2, 3] = -at
                    m2[:3, :3] = hole.frame
                    m2[:3, 3] = hole.frame @ np.r_[to, rise]
                    best = (score, Fit(m2 @ turn @ m1, hole.normal, float(depth), float(gap), ("loop", i), float(hug), float(touch / small)))
    return best and best[1]


def fit_curved(a, b):
    best = None
    for i, hole in enumerate(a.curves):
        for peg in b.curves:
            gap = (peg.radius - hole.radius) * (1 if hole.outward else -1)
            room = (hole.high - hole.low) - (peg.high - peg.low)
            side = (hole.span - peg.span) * hole.radius / 2
            if hole.outward == peg.outward or not -0.05 <= gap <= MAX_GAP or not -0.05 <= room / 2 <= MAX_GAP or not -0.1 <= side <= 2 * MAX_GAP:
                continue
            m = trimesh.transformations.rotation_matrix(hole.middle - peg.middle, [0, 0, 1])
            move = np.r_[hole.center, (hole.low + hole.high) / 2] - m[:3, :3] @ np.r_[peg.center, (peg.low + peg.high) / 2]
            m[:3, 3] = move
            area = hole.span * hole.radius * (hole.high - hole.low)
            out = np.array([np.cos(hole.middle), np.sin(hole.middle), 0]) * (1 if hole.outward else -1)
            if best is None or area > best[0]:
                best = (area, Fit(m, out, 0.0, float(gap), ("curve", i)))
    return best and best[1]


def fit(a, b, cache=None):
    """Where b goes on a, or None. Try both orders: a is the one that stays on the table."""
    if np.allclose(a.mesh.extents, b.mesh.extents, atol=0.05) and abs(a.mesh.area - b.mesh.area) < 0.01 * a.mesh.area:
        return None  # two copies of the same piece
    return fit_curved(a, b) or fit_flat(a, b, {} if cache is None else cache)


def rest(a, b):
    """No joint, but the names say b stands on a: flat bottom on the biggest flat top, centered, as printed."""
    tops = [p for p in a.loops if p.normal[2] > 0.999 and p.height > a.mesh.bounds[1][2] - 0.1]
    if not tops:
        return None
    top = tops[0]
    foot = b.mesh.triangles_center[(b.mesh.face_normals[:, 2] < -0.99) & (b.mesh.triangles_center[:, 2] < b.mesh.bounds[0][2] + 0.1)]
    if len(foot) < 2:
        return None
    ground = MultiPoint(foot[:, :2]).convex_hull
    if ground.area > top.shape.area or ground.area < 0.15 * top.shape.area:
        return None
    m = np.eye(4)
    m[:3, 3] = [top.shape.centroid.x - ground.centroid.x, top.shape.centroid.y - ground.centroid.y, top.height - b.mesh.bounds[0][2]]
    return Fit(m, np.array([0, 0, 1.0]), 0.0, 0.0, ("top", 0))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    first, second = (pieces(p) for p in sys.argv[1:])
    for one in first:
        for two in second:
            for x, y, names in ((one, two, "a segunda na primeira"), (two, one, "a primeira na segunda")):
                if found := fit(x, y):
                    print(f"Encaixa, {names}: entra {found.depth:.1f} mm, folga {found.gap:.2f} mm\n{found.matrix.round(2)}")
