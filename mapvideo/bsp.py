"""Q3/ET-BSP (IBSP v47) lesen: Entities, Brushes und eine einfache Kollision.

Damit plant die Kamera ihre Fahrten: Punkte im Fels/Wand/außerhalb der Map werden
erkannt (Blatt ohne Cluster = Void, Punkt in einem soliden Brush = Wand), Sichtlinien
werden in kleinen Schritten abgetastet.
"""
from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass, field

CONTENTS_SOLID = 0x1
CONTENTS_PLAYERCLIP = 0x10000
SURF_SKY = 0x4

Vec = tuple[float, float, float]


@dataclass
class Brush:
    sides: list[tuple[Vec, float]]  # (normal, dist)
    solid: bool


@dataclass
class Bsp:
    entities: list[dict[str, str]]
    shaders: list[tuple[str, int, int]]  # name, surfaceFlags, contentFlags
    planes: list[tuple[Vec, float]]
    nodes: list[tuple[int, int, int]]  # plane, child0, child1
    leafs: list[tuple[int, int, int]]  # cluster, firstLeafBrush, numLeafBrushes
    leafbrushes: list[int]
    brushes: list[Brush]
    models: list[tuple[Vec, Vec]]  # mins, maxs
    sky_shaders: set[int] = field(default_factory=set)

    # ------------------------------------------------------------------ Laden
    @classmethod
    def parse(cls, data: bytes) -> "Bsp":
        if data[:4] != b"IBSP":
            raise ValueError("keine Q3/ET-BSP")
        lumps = [struct.unpack_from("<ii", data, 8 + i * 8) for i in range(17)]

        def lump(i: int) -> bytes:
            off, ln = lumps[i]
            return data[off:off + ln]

        ents = parse_entities(lump(0).split(b"\0", 1)[0].decode("latin-1"))

        raw = lump(1)
        shaders = []
        for o in range(0, len(raw) - 71, 72):
            name = raw[o:o + 64].split(b"\0", 1)[0].decode("latin-1")
            sf, cf = struct.unpack_from("<ii", raw, o + 64)
            shaders.append((name, sf, cf))

        raw = lump(2)
        planes = [((a, b, c), d) for a, b, c, d in struct.iter_unpack("<4f", raw[: len(raw) // 16 * 16])]

        raw = lump(3)
        nodes = [(p, c0, c1) for p, c0, c1, *_ in struct.iter_unpack("<9i", raw[: len(raw) // 36 * 36])]

        raw = lump(4)
        leafs = [(t[0], t[10], t[11]) for t in struct.iter_unpack("<12i", raw[: len(raw) // 48 * 48])]

        raw = lump(6)
        leafbrushes = [v[0] for v in struct.iter_unpack("<i", raw[: len(raw) // 4 * 4])]

        raw = lump(7)
        models = []
        for t in struct.iter_unpack("<6f4i", raw[: len(raw) // 40 * 40]):
            models.append(((t[0], t[1], t[2]), (t[3], t[4], t[5])))

        raw = lump(9)
        sides = list(struct.iter_unpack("<2i", raw[: len(raw) // 8 * 8]))

        raw = lump(8)
        brushes = []
        for first, num, shader in struct.iter_unpack("<3i", raw[: len(raw) // 12 * 12]):
            cf = shaders[shader][2] if 0 <= shader < len(shaders) else 0
            bs = [planes[sides[i][0]] for i in range(first, first + num) if 0 <= sides[i][0] < len(planes)]
            brushes.append(Brush(bs, bool(cf & (CONTENTS_SOLID | CONTENTS_PLAYERCLIP))))

        sky = {i for i, s in enumerate(shaders) if s[1] & SURF_SKY}
        return cls(ents, shaders, planes, nodes, leafs, leafbrushes, brushes, models, sky)

    # ------------------------------------------------------------- Kollision
    def leaf_at(self, p: Vec) -> int:
        n = 0
        while n >= 0:
            plane, c0, c1 = self.nodes[n]
            (nx, ny, nz), d = self.planes[plane]
            n = c0 if nx * p[0] + ny * p[1] + nz * p[2] - d >= 0 else c1
        return -n - 1

    def is_solid(self, p: Vec, margin: float = 0.0) -> bool:
        """Void (außerhalb der Map) oder in einer Wand. margin = Abstand, den die Kamera halten soll."""
        leaf = self.leaf_at(p)
        cluster, first, num = self.leafs[leaf]
        if cluster < 0:
            return True
        for i in range(first, first + num):
            b = self.brushes[self.leafbrushes[i]]
            if not b.solid or not b.sides:
                continue
            if all(nx * p[0] + ny * p[1] + nz * p[2] - d <= margin for (nx, ny, nz), d in b.sides):
                return True
        if margin > 0:
            # Brushes aus Nachbarblättern: grob über Probepunkte rundherum
            for dx, dy, dz in ((margin, 0, 0), (-margin, 0, 0), (0, margin, 0), (0, -margin, 0), (0, 0, margin), (0, 0, -margin)):
                if self.is_solid((p[0] + dx, p[1] + dy, p[2] + dz)):
                    return True
        return False

    def clear_line(self, a: Vec, b: Vec, step: float = 12.0, margin: float = 0.0) -> bool:
        dist = math.dist(a, b)
        n = max(1, int(dist / step))
        for i in range(n + 1):
            t = i / n
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
            if self.is_solid(p, margin if 0 < i < n else 0.0):
                return False
        return True

    def trace_down(self, p: Vec, max_dist: float = 4096, step: float = 8.0) -> float | None:
        """Abstand bis zum Boden unter p (None = kein Boden in Reichweite)."""
        z = 0.0
        while z < max_dist:
            if self.is_solid((p[0], p[1], p[2] - z)):
                return z
            z += step
        return None

    def ceiling(self, p: Vec, max_dist: float = 4096, step: float = 16.0) -> float:
        """Freie Höhe über p (bis Decke/Himmel)."""
        z = 0.0
        while z < max_dist and not self.is_solid((p[0], p[1], p[2] + z + step)):
            z += step
        return z

    @property
    def world_bounds(self) -> tuple[Vec, Vec]:
        return self.models[0]


def parse_entities(text: str) -> list[dict[str, str]]:
    ents = []
    for block in re.findall(r"\{(.*?)\}", text, re.S):
        ent = {}
        for k, v in re.findall(r'"([^"]*)"\s+"([^"]*)"', block):
            ent[k.lower()] = v
        ents.append(ent)
    return ents


def vec(s: str | None) -> Vec | None:
    if not s:
        return None
    try:
        x, y, z = (float(v) for v in s.split()[:3])
    except ValueError:
        return None
    return (x, y, z)
