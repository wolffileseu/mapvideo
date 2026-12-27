"""Kamerafahrten aus der Map-Geometrie planen.

Interessante Stellen (POIs) kommen aus der Map selbst: Limbo-Kameras des Mappers,
Missionsziele, Spawn-Bereiche, Intermission-Punkte. Für jede Stelle wird eine freie
Kameraposition gesucht (nicht in Wand/Void, freie Sicht) und daraus eine ruhige
Fahrt (Orbit, Kran, Dolly) berechnet. Ergebnis: eine Liste von Frames
(x, y, z, pitch, yaw) für "freecamsetpos".
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .bsp import Bsp, Vec, vec


@dataclass
class Poi:
    target: Vec
    label: str | None
    kind: str              # limbo, objective, spawn, intermission, model
    eye: Vec | None = None  # vom Mapper vorgegebene Kameraposition
    weight: float = 1.0


@dataclass
class Shot:
    frames: list[tuple[float, float, float, float, float]]
    label: str | None
    kind: str


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _lerp(a: Vec, b: Vec, t: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def look_angles(eye: Vec, target: Vec) -> tuple[float, float]:
    dx, dy, dz = target[0] - eye[0], target[1] - eye[1], target[2] - eye[2]
    yaw = math.degrees(math.atan2(dy, dx))
    pitch = -math.degrees(math.atan2(dz, math.hypot(dx, dy)))  # ET: positiv = nach unten
    return pitch, yaw


def find_pois(bsp: Bsp) -> list[Poi]:
    by_name = {e["targetname"]: e for e in bsp.entities if e.get("targetname")}
    pois: list[Poi] = []

    def target_of(e) -> Vec | None:
        t = by_name.get(e.get("target", ""))
        return vec(t.get("origin")) if t else None

    for e in bsp.entities:
        cls = e.get("classname", "").lower()
        o = vec(e.get("origin"))
        if cls == "info_limbo_camera" and o:
            t = target_of(e)
            if t:
                pois.append(Poi(t, None, "limbo", eye=o, weight=1.5))
        elif cls == "trigger_objective_info":
            m = e.get("model", "")
            if m.startswith("*") and m[1:].isdigit() and int(m[1:]) < len(bsp.models):
                mn, mx = bsp.models[int(m[1:])]
                c = ((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2] + min(64.0, (mx[2] - mn[2]) / 2))
                if o:
                    c = _add(c, o)
                label = e.get("track")
                if label and label.lower().startswith("the "):
                    label = label[4:]
                pois.append(Poi(c, label[:1].upper() + label[1:] if label else None, "objective", weight=2.0))
        elif cls == "info_player_intermission" and o:
            pois.append(Poi(target_of(e) or o, None, "intermission", eye=o if target_of(e) else None, weight=1.2))

    # Spawn-Bereiche: Spawnpunkte nach Nähe bündeln
    spawns = [vec(e.get("origin")) for e in bsp.entities
              if e.get("classname", "").lower() in ("team_ctf_redspawn", "team_ctf_bluespawn", "info_player_deathmatch")]
    for c in _clusters([s for s in spawns if s], 600):
        pois.append(Poi((c[0], c[1], c[2] + 48), None, "spawn", weight=1.0))

    # Doppelte (sehr nahe) Ziele zusammenfassen, beschriftete behalten
    out: list[Poi] = []
    for p in sorted(pois, key=lambda p: (-p.weight, p.label is None)):
        if all(math.dist(p.target, q.target) > 350 for q in out):
            out.append(p)
    return out


def _clusters(points: list[Vec], radius: float) -> list[Vec]:
    groups: list[list[Vec]] = []
    for p in points:
        for g in groups:
            if math.dist(p, g[0]) < radius:
                g.append(p)
                break
        else:
            groups.append([p])
    groups.sort(key=len, reverse=True)
    return [tuple(sum(c) / len(g) for c in zip(*g)) for g in groups]


class Planner:
    def __init__(self, bsp: Bsp, fps: int, seed: int = 1):
        self.bsp = bsp
        self.fps = fps
        self.rng = random.Random(seed)

    # ------------------------------------------------------------- Hilfen
    def _free(self, p: Vec) -> bool:
        return not self.bsp.is_solid(p, margin=20)

    def _sees(self, eye: Vec, target: Vec) -> bool:
        # Ziel liegt oft in/an einem Brush: die letzten 40 Einheiten nicht prüfen
        d = math.dist(eye, target)
        end = _lerp(eye, target, max(0.0, (d - 40) / d)) if d > 60 else eye
        return self.bsp.clear_line(eye, end, step=16)

    def _path_ok(self, pts: list[Vec], target: Vec | None) -> bool:
        for i, p in enumerate(pts):
            if not self._free(p):
                return False
            if i and not self.bsp.clear_line(pts[i - 1], p, step=16, margin=12):
                return False
            if target and i % 3 == 0 and not self._sees(p, target):
                return False
        return True

    def _ground_target(self, t: Vec) -> Vec:
        """Ziel knapp über den Boden legen (Mittelpunkte hängen oft in der Luft/Wand)."""
        if self.bsp.is_solid(t):
            for dz in range(16, 256, 16):
                if not self.bsp.is_solid((t[0], t[1], t[2] + dz)):
                    return (t[0], t[1], t[2] + dz + 32)
            return t
        down = self.bsp.trace_down(t, 512)
        if down is not None and down > 96:
            return (t[0], t[1], t[2] - down + 64)
        return t

    # ------------------------------------------------------------- Fahrten
    def orbit(self, poi: Poi, seconds: float, close: bool = False) -> Shot | None:
        t = self._ground_target(poi.target)
        radii = (260, 200, 340, 150) if close else (480, 380, 600, 300, 220)
        heights = (120, 60, 180) if close else (220, 150, 300, 90)
        sweep = math.radians(self.rng.choice((-1, 1)) * (28 if close else 40))
        best = None
        for r in radii:
            for h in heights:
                for a_deg in range(0, 360, 20):
                    a0 = math.radians(a_deg + self.rng.uniform(-8, 8))
                    pts = [(t[0] + r * math.cos(a0 + sweep * k / 6), t[1] + r * math.sin(a0 + sweep * k / 6), t[2] + h)
                           for k in range(7)]
                    if self._path_ok(pts, t):
                        # bevorzugt: Blick über freie Fläche (Kamera hat Luft nach oben)
                        score = r * 0.6 + h + min(self.bsp.ceiling(pts[0], 600), 600) * 0.3
                        if not best or score > best[0]:
                            best = (score, r, h, a0)
                if best and best[1] == r:
                    break
            if best:
                break
        if not best:
            return None
        _, r, h, a0 = best
        n = int(seconds * self.fps)
        frames = []
        for i in range(n):
            k = _ease(i / max(1, n - 1))
            a = a0 + sweep * k
            eye = (t[0] + r * math.cos(a), t[1] + r * math.sin(a), t[2] + h - 20 * k)
            frames.append((*eye, *look_angles(eye, t)))
        return Shot(frames, poi.label, "orbit")

    def dolly(self, poi: Poi, seconds: float) -> Shot | None:
        """Vom Mapper gesetzte Kamera: langsam auf das Ziel zufahren."""
        if not poi.eye:
            return None
        start, t = poi.eye, poi.target
        if not self._free(start) or not self._sees(start, t):
            return None
        d = math.dist(start, t)
        end = _lerp(start, t, min(0.35, 300 / max(d, 1)))
        side = (-(t[1] - start[1]) / max(d, 1) * 80, (t[0] - start[0]) / max(d, 1) * 80, 24)
        end = _add(end, side)
        if not self._path_ok([_lerp(start, end, k / 6) for k in range(7)], t):
            end = _lerp(start, t, 0.15)
            if not self._path_ok([_lerp(start, end, k / 6) for k in range(7)], t):
                end = start
        n = int(seconds * self.fps)
        frames = []
        for i in range(n):
            eye = _lerp(start, end, _ease(i / max(1, n - 1)))
            frames.append((*eye, *look_angles(eye, t)))
        return Shot(frames, poi.label, "dolly")

    def crane(self, poi: Poi, seconds: float) -> Shot | None:
        """Eröffnung: von nah am Boden hoch über die Stelle steigen und dabei drehen."""
        t = self._ground_target(poi.target)
        for r in (420, 320, 520, 240):
            for a_deg in range(0, 360, 30):
                a0 = math.radians(a_deg)
                base = (t[0] + r * math.cos(a0), t[1] + r * math.sin(a0), t[2] + 80)
                if not self._free(base):
                    continue
                top = min(self.bsp.ceiling(base, 1400) - 48, 1100)
                if top < 400:
                    continue
                sweep = math.radians(50)
                pts = [(t[0] + r * math.cos(a0 + sweep * k / 6), t[1] + r * math.sin(a0 + sweep * k / 6), base[2] + top * k / 6)
                       for k in range(7)]
                if not self._path_ok(pts, None):
                    continue
                n = int(seconds * self.fps)
                frames = []
                for i in range(n):
                    k = _ease(i / max(1, n - 1))
                    a = a0 + sweep * k
                    eye = (t[0] + r * math.cos(a), t[1] + r * math.sin(a), base[2] + top * k)
                    frames.append((*eye, *look_angles(eye, t)))
                return Shot(frames, None, "crane")
        return None

    # ------------------------------------------------------------- Ablauf
    def plan(self, seconds: float, shot_len: float = 8.0, close: bool = False, skip: set[int] | None = None) -> list[Shot]:
        """Fahrten für insgesamt ~seconds Sekunden. close=True: Detailaufnahmen."""
        pois = find_pois(self.bsp)
        shots: list[Shot] = []
        used: set[int] = set(skip or ())
        total = 0.0
        if not close and pois:
            # Eröffnung: Stelle mit viel Luft nach oben (Übersicht)
            for i, p in sorted(enumerate(pois), key=lambda ip: -self.bsp.ceiling(self._ground_target(ip[1].target), 1400)):
                s = self.crane(p, shot_len + 2)
                if s:
                    shots.append(s)
                    used.add(i)
                    total += shot_len + 2
                    break
        order = sorted(range(len(pois)), key=lambda i: (pois[i].kind != "objective", -pois[i].weight))
        rounds = 0
        while total < seconds - 2 and rounds < 3:
            progressed = False
            for i in order:
                if total >= seconds - 2:
                    break
                if i in used and rounds == 0:
                    continue
                p = pois[i]
                length = min(shot_len, seconds - total)
                s = None
                if p.eye and not close and rounds == 0:
                    s = self.dolly(p, length)
                if not s:
                    s = self.orbit(p, length, close=close or rounds > 0)
                if s:
                    shots.append(s)
                    used.add(i)
                    total += length
                    progressed = True
            if not progressed:
                break
            rounds += 1
            self.rng.seed(rounds * 7919)
        self.used = used
        return shots
