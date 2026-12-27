"""Wolffiles-API: zu einer Map die Wolffiles-Seite finden und Maps direkt von Wolffiles laden."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API = "https://wolffiles.eu/api/v1"
UA = {"User-Agent": "WolffilesMapVideo/1.0", "Accept": "application/json"}


@dataclass
class WfFile:
    id: int
    title: str
    slug: str
    map_name: str | None
    url: str
    download_url: str
    game: str | None
    category: str | None
    author: str | None = None

    @property
    def short_url(self) -> str:
        return re.sub(r"^https?://", "", self.url)


def _get(path: str, params: dict | None = None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def _wf(r: dict) -> WfFile:
    return WfFile(r["id"], r["title"], r["slug"], r.get("map_name"), r["url"], r["download_url"], r.get("game"), r.get("category"),
                  (r.get("original_author") or "").strip() or None)


def by_map(mapname: str) -> WfFile | None:
    """Wolffiles-Datei zu einem BSP-Mapnamen (genauer Treffer, beliebteste zuerst)."""
    try:
        res = _get("/files/by-map/" + urllib.parse.quote(mapname))["results"]
    except Exception:  # noqa: BLE001 – ohne Netz/API geht es auch ohne Link
        return None
    exact = [r for r in res if (r.get("map_name") or "").lower() == mapname.lower()]
    return _wf((exact or res)[0]) if res else None


def latest_maps(count: int, game: str = "ET") -> list[WfFile]:
    """Neueste Uploads mit Map (BSP erkannt)."""
    res = _get("/files/latest", {"game": game, "limit": 500})["results"]
    return [_wf(r) for r in res if r.get("map_name")][:count]


def find(term: str) -> WfFile | None:
    """Mapname, Wolffiles-Link oder Slug."""
    m = re.search(r"wolffiles\.eu/files/([^/?#]+)", term)
    slug = m.group(1) if m else term
    f = by_map(slug)
    if f:
        return f
    try:
        r = _get("/files/" + urllib.parse.quote(slug))
        return _wf(r.get("data", r))
    except Exception:  # noqa: BLE001
        pass
    try:
        res = _get("/files/search", {"q": term, "limit": 10})["results"]
    except Exception:  # noqa: BLE001
        return None
    for r in res:
        if r.get("slug") == slug or (r.get("map_name") or "").lower() == term.lower():
            return _wf(r)
    return None


def download(f: WfFile, dest_dir: Path, log=print) -> Path:
    req = urllib.request.Request(f.download_url, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=120) as r:
        cd = r.headers.get("Content-Disposition", "")
        m = re.search(r'filename="?([^";]+)', cd)
        name = m.group(1) if m else Path(urllib.parse.urlparse(r.geturl()).path).name or f"{f.slug}.zip"
        name = re.sub(r"[^\w.\-()\[\] ]", "_", name)
        dest = dest_dir / name
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as out:
            while chunk := r.read(1 << 20):
                out.write(chunk)
    tmp.replace(dest)
    log(f"   Von Wolffiles geladen: {f.title} ({name})")
    return dest


def fetch_waypoints(mapname: str, nav_dir: Path, log=print) -> bool:
    """Omni-Bot-Wegpunkte für die Map von Wolffiles holen (Server packt auch RAR/7z aus)."""
    import io
    import zipfile

    try:
        res = _get("/bots/" + urllib.parse.quote(mapname.lower()))["results"]
    except Exception:  # noqa: BLE001
        return False
    if not res:
        return False
    best = res[0]
    try:
        req = urllib.request.Request(best["download_url"], headers={"User-Agent": UA["User-Agent"]})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        nav_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                base = Path(n).name
                if base.lower().endswith((".way", ".gm")):
                    (nav_dir / base.lower()).write_bytes(z.read(n))
    except Exception as e:  # noqa: BLE001
        log(f"   Wegpunkte von Wolffiles nicht ladbar: {e}")
        return False
    log(f"   Bot-Wegpunkte von Wolffiles: {best['title']} ({best['url']})")
    return True


GAME_NAMES = {"ET": "Wolfenstein: Enemy Territory", "RtCW": "Return to Castle Wolfenstein",
              "ET Quake Wars": "Enemy Territory: Quake Wars", "True Combat Elite": "True Combat: Elite",
              "ETFortress": "ET: Fortress", "Wolf Classic": "Wolfenstein 3D"}


def bots_page(mapname: str) -> str | None:
    """Wolffiles-Seite mit Omni-Bot-Wegpunkten für die Map (für die Beschreibung)."""
    try:
        res = _get("/bots/" + urllib.parse.quote(mapname.lower()))["results"]
    except Exception:  # noqa: BLE001
        return None
    return res[0]["url"] if res else None
