"""Einmalige Einrichtung: saubere ET:Legacy-Installation, ET-Pakete und ffmpeg herunterladen."""
from __future__ import annotations

import platform
import re
import shutil
import tarfile
import urllib.request
import zipfile
from pathlib import Path

IS_WIN = platform.system() == "Windows"
UA = {"User-Agent": "mapvideo/1.0"}
ETL_PAGE = "https://www.etlegacy.com/download"
PAK_MIRROR = "https://mirror.etlegacy.com/etmain/"
FFMPEG = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
          + ("ffmpeg-master-latest-win64-gpl.zip" if IS_WIN else "ffmpeg-master-latest-linux64-gpl.tar.xz"))


def _get(url: str, dest: Path, log) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        last = -1
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 // total
                if pct // 10 != last:
                    last = pct // 10
                    log(f"   {dest.name}: {pct} %")
    tmp.replace(dest)
    return dest


def _etl_url(log) -> tuple[str, str]:
    """Aktuellen ET:Legacy-Download für dieses System finden (Dateiname aus Content-Disposition)."""
    want = re.compile(r"etlegacy-v[\d.]+-x64\.zip$" if IS_WIN else r"etlegacy-v[\d.]+-x86_64\.tar\.gz$")
    html = urllib.request.urlopen(urllib.request.Request(ETL_PAGE, headers=UA), timeout=30).read().decode("utf-8", "replace")
    for link in dict.fromkeys(re.findall(r"https://www\.etlegacy\.com/download/file/\d+", html)):
        req = urllib.request.Request(link, method="HEAD", headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            m = re.search(r'filename="?([^";]+)', r.headers.get("Content-Disposition", ""))
            if m and want.search(m.group(1)):
                return link, m.group(1)
    raise RuntimeError("ET:Legacy-Download nicht gefunden – bitte etlegacy.com prüfen")


def game_ready(game: Path) -> bool:
    exe = game / ("etl.exe" if IS_WIN else "etl." + platform.machine())
    return exe.exists() and all((game / "etmain" / f"pak{i}.pk3").exists() for i in range(3))


def ensure_game(game: Path, cache: Path, log) -> None:
    if game_ready(game):
        return
    log("Lade ET:Legacy (einmalig) …")
    url, name = _etl_url(log)
    arc = _get(url, cache / name, log)
    tmp = cache / "etl_unpack"
    shutil.rmtree(tmp, ignore_errors=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(arc) as z:
            z.extractall(tmp)
    else:
        with tarfile.open(arc) as t:
            t.extractall(tmp, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(tmp)
    inner = next(p for p in tmp.iterdir() if p.is_dir())
    shutil.rmtree(game, ignore_errors=True)
    shutil.move(str(inner), str(game))
    shutil.rmtree(tmp, ignore_errors=True)
    if not IS_WIN:
        for f in game.glob("etl*"):
            f.chmod(0o755)
    for i in range(3):
        log(f"Lade pak{i}.pk3 (Original-Daten von Enemy Territory) …")
        _get(PAK_MIRROR + f"pak{i}.pk3", game / "etmain" / f"pak{i}.pk3", log)
    log("ET:Legacy ist eingerichtet.")


def ensure_ffmpeg(tools: Path, cache: Path, log) -> Path:
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    found = next(tools.rglob(exe), None) if tools.exists() else None
    if found:
        return found.parent
    log("Lade ffmpeg (einmalig) …")
    arc = _get(FFMPEG, cache / FFMPEG.rsplit("/", 1)[1], log)
    tools.mkdir(parents=True, exist_ok=True)
    if arc.name.endswith(".zip"):
        with zipfile.ZipFile(arc) as z:
            z.extractall(tools)
    else:
        with tarfile.open(arc) as t:
            t.extractall(tools, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(tools)
    found = next(tools.rglob(exe))
    if not IS_WIN:
        found.chmod(0o755)
        (found.parent / "ffprobe").chmod(0o755)
    return found.parent


def clean_game(game: Path, home: Path) -> None:
    """Saubere Installation: nur Original-Pakete und ET:Legacy selbst, keine fremden pk3s."""
    for folder in (game / "etmain", game / "legacy", home / "etmain", home / "legacy"):
        if not folder.exists():
            continue
        for f in folder.glob("*.pk3"):
            n = f.name.lower()
            if re.fullmatch(r"pak[0-2]\.pk3", n) or n.startswith("legacy_v"):
                continue
            f.unlink()
    # reparierte Map-Scripts der letzten Map (scriptfix.py)
    for f in (game / "etmain" / "maps").glob("*.script"):
        f.unlink()
