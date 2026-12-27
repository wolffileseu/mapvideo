"""Infos aus einer Map-pk3: BSP, Name, Autor, Levelshot."""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class MapInfo:
    pk3: Path
    mapname: str          # Name für /devmap (= BSP-Dateiname ohne .bsp)
    bsp: bytes
    title: str            # Langer Name aus .arena, sonst mapname
    author: str | None
    briefing: str | None
    levelshot: bytes | None
    levelshot_ext: str | None


def strip_colors(s: str) -> str:
    return re.sub(r"\^.", "", s).strip()


def read_map(pk3: Path, wanted: str | None = None) -> list[MapInfo]:
    """Alle Maps einer pk3 (meist genau eine)."""
    out = []
    with zipfile.ZipFile(pk3) as z:
        names = z.namelist()
        lower = {n.lower(): n for n in names}
        bsps = [n for n in names if n.lower().startswith("maps/") and n.lower().endswith(".bsp")]
        arenas = {}
        for n in names:
            if n.lower().startswith("scripts/") and n.lower().endswith(".arena"):
                txt = z.read(n).decode("latin-1", "replace")
                for block in re.findall(r"\{(.*?)\}", txt, re.S):
                    kv = {k.lower(): v for k, v in re.findall(r'(\w+)\s+"([^"]*)"', block)}
                    if "map" in kv:
                        arenas[kv["map"].lower()] = kv
        for b in bsps:
            mapname = Path(b).stem
            if wanted and mapname.lower() != wanted.lower():
                continue
            a = arenas.get(mapname.lower(), {})
            shot = None
            ext = None
            for e in ("jpg", "tga", "png"):
                key = f"levelshots/{mapname.lower()}.{e}"
                if key in lower:
                    shot, ext = z.read(lower[key]), e
                    break
            briefing = a.get("briefing")
            out.append(MapInfo(
                pk3=pk3,
                mapname=mapname,
                bsp=z.read(b),
                title=strip_colors(a.get("longname") or mapname),
                author=strip_colors(a["author"]) if a.get("author") else None,
                briefing=strip_colors(briefing.replace("*", "\n")) if briefing else None,
                levelshot=shot,
                levelshot_ext=ext,
            ))
    return out
