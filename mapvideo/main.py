"""Wolffiles Map-Video: pk3 in den Ordner "input" legen → fertiges YouTube-Video.

Ablauf je Map: saubere ET:Legacy-Installation → Map mit Bots spielen und Demo aufnehmen
→ Kamerafahrten über die Map planen → Demo als Video rendern → Schnitt mit Titel,
Einblendungen und Abspann → Upload auf YouTube.
"""
from __future__ import annotations

import argparse
import datetime as dt
import platform
import random
import shutil
import sys
import time
import tomllib
import traceback
import zipfile
import zlib
from pathlib import Path

from . import __version__
from .bsp import Bsp
from .camera import Planner
from .game import Game, GameError
from .pk3 import read_map
from .setup import clean_game, ensure_ffmpeg, ensure_game
from .video import Editor, Segment
from . import wolffiles, encoder, scriptfix
from .i18n import set_lang, tr
from .thumbnail import PsdTemplate, find_template, split_title

IS_WIN = platform.system() == "Windows"

DEFAULT_CONFIG = """# Wolffiles Map-Video – Einstellungen
# Änderungen gelten ab der nächsten Map.

[allgemein]
sprache = "de"               # de = Deutsch, en = English

[video]
breite = 1920
hoehe = 1080
fps = 60
ueberflug_sekunden = 90      # Kamerafahrten über die Map
gameplay_sekunden = 150      # Bots spielen (ohne Wegpunkte: Detailaufnahmen)
qualitaet = 18               # 14 = sehr gut/groß, 23 = kleiner
encoder = "auto"            # auto = Grafikkarte nutzen wenn möglich (NVIDIA/Intel/AMD), "libx264" = nur Prozessor
format = "auto"             # auto = H.265 (kleinere Datei), wenn die Grafikkarte es kann, sonst H.264. "h264" = immer H.264
abspann_sekunden = 6
intro = true                 # Wolffiles-Intro vorn (eigenes: vorlage/intro.mp4)

[bots]
anzahl = 12                  # 6 gegen 6

[musik]
# MP3/OGG/WAV in den Ordner "musik" legen – pro Video wird eine zufällig gewählt
spielsound = false           # false = nur Musik (kein Spielton). true = Spielton + Musik leise darunter
lautstaerke = 0.22           # Musik-Lautstärke, wenn spielsound = true
laenge_nach_musik = true     # Videolänge = Länge des zufällig gewählten Songs (Überflug/Gameplay im selben Verhältnis)

[youtube]
hochladen = true
sichtbarkeit = "private"     # private, unlisted oder public
vor_upload_pruefen = true    # vor jedem Upload anhalten: Titel/Tags/Beschreibung/Vorschaubild ändern
playlist = ""                # optional: Playlist-ID
tags = ["Wolfenstein", "Enemy Territory", "ET", "ET Legacy", "W:ET", "Map", "Wolffiles"]
titel = "{titel} – {spiel} Map"
# Platzhalter: {titel} {mapname} {spiel} {autor} {briefing} {wolffiles_link} {bots_zeile} {hashtags} {kapitel}
beschreibung = '''{briefing}

🎮 Game: {spiel}
🗺️ Map: {titel} ({mapname})
🛠️ Created by: {autor}

⬇️ Download: {wolffiles_link}{bots_zeile}

⏱️ Chapters:
{kapitel}

🏷️ Tags:
{hashtags}

🎥 Automatic flyover and bot gameplay, recorded with ET: Legacy.
🌐 Wolffiles.eu – the community archive for Wolfenstein: Enemy Territory, Return to Castle Wolfenstein & more:
over 7,500 files and 4,500 maps, server tracker, server browser and Wayback archive → https://wolffiles.eu'''
"""


_EN_COMMENTS = [
    ("# Wolffiles Map-Video – Einstellungen\n# Änderungen gelten ab der nächsten Map.",
     "# Wolffiles Map-Video – settings\n# Changes apply from the next map on."),
    ('sprache = "de"               # de = Deutsch, en = English', 'sprache = "en"               # language: de = Deutsch, en = English'),
    ("# Kamerafahrten über die Map", "# flyover seconds (camera paths over the map)"),
    ("# Bots spielen (ohne Wegpunkte: Detailaufnahmen)", "# bot gameplay seconds (without waypoints: detail shots)"),
    ("# 14 = sehr gut/groß, 23 = kleiner", "# quality: 14 = best/large, 23 = smaller"),
    ("# auto = Grafikkarte nutzen wenn möglich (NVIDIA/Intel/AMD), \"libx264\" = nur Prozessor",
     "# auto = use the graphics card if possible (NVIDIA/Intel/AMD), \"libx264\" = CPU only"),
    ("# auto = H.265 (kleinere Datei), wenn die Grafikkarte es kann, sonst H.264. \"h264\" = immer H.264",
     "# auto = H.265 (smaller file) if the graphics card can do it, else H.264. \"h264\" = always H.264"),
    ("abspann_sekunden = 6", "abspann_sekunden = 6         # outro seconds"),
    ("# Wolffiles-Intro vorn (eigenes: vorlage/intro.mp4)", "# Wolffiles intro at the start (own one: vorlage/intro.mp4)"),
    ("# 6 gegen 6", "# number of bots (6 vs 6)"),
    ("# MP3/OGG/WAV in den Ordner \"musik\" legen – pro Video wird eine zufällig gewählt",
     "# put MP3/OGG/WAV files into the \"musik\" folder – one is picked at random per video"),
    ("# false = nur Musik (kein Spielton). true = Spielton + Musik leise darunter",
     "# game sound: false = music only. true = game sound + quiet music underneath"),
    ("# Musik-Lautstärke, wenn spielsound = true", "# music volume when spielsound = true"),
    ("# Videolänge = Länge des zufällig gewählten Songs (Überflug/Gameplay im selben Verhältnis)",
     "# video length = length of the chosen song (flyover/gameplay keep their ratio)"),
    ("hochladen = true", "hochladen = true             # upload to YouTube"),
    ("# private, unlisted oder public", "# visibility: private, unlisted or public"),
    ("# vor jedem Upload anhalten: Titel/Tags/Beschreibung/Vorschaubild ändern",
     "# pause before each upload to edit title/tags/description/thumbnail"),
    ("# optional: Playlist-ID", "# optional: playlist ID"),
    ("# Platzhalter:", "# placeholders:"),
]


def default_config(lang: str) -> str:
    text = DEFAULT_CONFIG
    if lang == "en":
        for de, en in _EN_COMMENTS:
            text = text.replace(de, en, 1)
    return text


def ask_language() -> str:
    """Beim ersten Start: Sprache wählen (ohne Konsole: Deutsch)."""
    if not sys.stdin or not sys.stdin.isatty():
        return "de"
    print("\n  Sprache / Language\n  1 = Deutsch\n  2 = English\n")
    while True:
        try:
            a = input("  > ").strip().lower()
        except EOFError:
            return "de"
        if a in ("1", "d", "de", "deutsch", ""):
            return "de"
        if a in ("2", "e", "en", "english"):
            return "en"


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


class Log:
    def __init__(self, file: Path):
        self.file = file

    def __call__(self, msg: str) -> None:
        line = f"[{dt.datetime.now():%H:%M:%S}] {tr(msg)}"
        print(line, flush=True)
        with open(self.file, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def load_config(base: Path) -> dict:
    cfg_file = base / "einstellungen.toml"
    if not cfg_file.exists():
        cfg_file.write_text(default_config(ask_language()), encoding="utf-8")
    defaults = tomllib.loads(DEFAULT_CONFIG)
    user = tomllib.loads(cfg_file.read_text(encoding="utf-8"))
    if "sprache" not in user.get("allgemein", {}):   # ältere Einstellungen: einmal fragen und eintragen
        lang = ask_language()
        cfg_file.write_text(f'[allgemein]\nsprache = "{lang}"               # de = Deutsch, en = English\n\n'
                            + cfg_file.read_text(encoding="utf-8"), encoding="utf-8")
        user = tomllib.loads(cfg_file.read_text(encoding="utf-8"))
    yt = user.get("youtube", {})
    if "Automatischer Überflug" in yt.get("beschreibung", ""):   # alte deutsche Vorlage → neue englische
        yt.pop("beschreibung", None)
        if yt.get("titel") == "{titel} – Wolfenstein: Enemy Territory Map":
            yt.pop("titel")
    for sec, vals in defaults.items():
        vals.update(user.get(sec, {}))
    set_lang(defaults["allgemein"]["sprache"])
    return defaults


def find_nav(game: Path, mapname: str) -> bool:
    nav = game / "legacy" / "omni-bot" / "et" / "nav"
    return any(p.stem.lower() == mapname.lower() for p in nav.glob("*.way")) if nav.exists() else False


def install_inputs(src: Path, game: Path, log) -> list[Path]:
    """pk3 (auch aus zip) nach etmain; mitgelieferte Wegpunkte (.way/_goals.gm) zu Omni-Bot."""
    nav = game / "legacy" / "omni-bot" / "et" / "nav"
    nav.mkdir(parents=True, exist_ok=True)
    pk3s = []
    if src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            for n in z.namelist():
                low = n.lower()
                name = Path(n).name
                if low.endswith(".pk3"):
                    (game / "etmain" / name).write_bytes(z.read(n))
                    pk3s.append(game / "etmain" / name)
                elif low.endswith(".way") or low.endswith("_goals.gm"):
                    (nav / name).write_bytes(z.read(n))
                    log(f"   Wegpunkte übernommen: {name}")
    else:
        dst = game / "etmain" / src.name
        shutil.copy2(src, dst)
        pk3s.append(dst)
    for extra in list(src.parent.glob("*.way")) + list(src.parent.glob("*_goals.gm")):
        shutil.copy2(extra, nav / extra.name)
        log(f"   Wegpunkte übernommen: {extra.name}")
    return pk3s


def plan_shots(bsp: Bsp, fps: int, mapname: str, fly: float, play: float, has_nav: bool) -> tuple[list, list]:
    """Kamerafahrten und – wenn keine Bots spielen – Detailaufnahmen."""
    # gleichbleibend je Map: hash() ergäbe bei jedem Programmstart andere Fahrten
    shots = Planner(bsp, fps, seed=zlib.crc32(mapname.encode()) & 0xFFFF).plan(fly)
    if not shots:
        raise RuntimeError("Keine freie Kameraposition gefunden – Map ungewöhnlich aufgebaut?")
    return shots, [] if has_nav else Planner(bsp, fps, seed=7).plan(play, shot_len=7, close=True)


def empty_script(mapname: str, game: Path) -> None:
    """Leeres Map-Script neben die pk3s legen: Die Map lädt dann ohne Missionsziele, Türen und Bots gehen."""
    (game / "etmain" / "maps").mkdir(parents=True, exist_ok=True)
    (game / "etmain" / "maps" / f"{mapname}.script").write_text("game_manager\n{\n\tspawn\n\t{\n\t}\n}\n", encoding="latin-1")


def fix_script(pk3: Path, mapname: str, game: Path, log) -> bool:
    """Fehlerhaftes Map-Script repariert neben die pk3s legen (lose Dateien gehen im Spiel vor)."""
    try:
        with zipfile.ZipFile(pk3) as z:
            name = next((n for n in z.namelist() if n.lower() == f"maps/{mapname.lower()}.script"), None)
            fixed = scriptfix.repair(z.read(name).decode("latin-1")) if name else None
    except (OSError, zipfile.BadZipFile):
        return False
    if fixed is None:
        return False
    (game / "etmain" / "maps").mkdir(parents=True, exist_ok=True)
    (game / "etmain" / "maps" / f"{mapname}.script").write_text(fixed, encoding="latin-1", newline="")
    log("   Das Script der Map hat einen Klammerfehler – für das Video repariert")
    return True


def process(src: Path, base: Path, cfg: dict, log) -> list[Path]:
    game_dir, home = base / "daten" / "etlegacy", base / "daten" / "home"
    ffdir = ensure_ffmpeg(base / "daten" / "ffmpeg", base / "daten" / "downloads", log)
    ensure_game(game_dir, base / "daten" / "downloads", log)
    from .game import prefer_dgpu, stop_leftovers
    # vor dem Aufräumen: ein noch laufendes Spiel hält pk3s und Protokoll fest (WinError 32)
    if stop_leftovers(Game(game_dir, home).exe):
        log("   Ein altes ET:Legacy lief noch im Hintergrund – beendet")
    clean_game(game_dir, home)
    prefer_dgpu(game_dir / "etl.exe")
    for ff in ffdir.glob("ffmpeg*"):
        prefer_dgpu(ff)
    v = cfg["video"]
    w, h, fps = int(v["breite"]), int(v["hoehe"]), int(v["fps"])
    fly0, play0 = float(v["ueberflug_sekunden"]), float(v["gameplay_sekunden"])
    out_dir = base / "fertig"
    results = []

    pk3s = install_inputs(src, game_dir, log)
    infos = [(pk3, info) for pk3 in pk3s for info in read_map(pk3)]
    if not infos:
        raise RuntimeError("In der Datei ist keine Map (.bsp) – vielleicht nur ein Zusatz zu einer Map")
    same_file: dict[Path, wolffiles.WfFile] = {}
    for pk3, info in infos:
        log(f"Map {info.mapname} – „{info.title}“" + (f" von {info.author}" if info.author else ""))
        # zweite Map derselben Datei (…_noon): Wolffiles kennt je Datei nur einen Mapnamen – gleiche Seite nehmen
        wf = wolffiles.by_map(info.mapname) or same_file.get(pk3)
        if wf:
            same_file.setdefault(pk3, wf)
        log(f"   Wolffiles: {wf.url}" if wf else "   Auf Wolffiles nicht gefunden – Link auf die Startseite")
        link = wf.url if wf else "https://wolffiles.eu"
        link_short = wf.short_url if wf else "wolffiles.eu"
        bsp = Bsp.parse(info.bsp)
        has_nav = find_nav(game_dir, info.mapname)
        if not has_nav and wolffiles.fetch_waypoints(info.mapname, game_dir / "legacy" / "omni-bot" / "et" / "nav", log):
            has_nav = find_nav(game_dir, info.mapname)
        bots = int(cfg["bots"]["anzahl"]) if has_nav else 0
        log("   Wegpunkte gefunden – Bots spielen mit" if has_nav
            else "   Keine Wegpunkte – statt Bot-Gameplay gibt es Detailaufnahmen")

        music_files = [p for p in (base / "musik").glob("*") if p.suffix.lower() in (".mp3", ".ogg", ".wav", ".m4a", ".flac")]
        music = random.choice(music_files) if music_files else None
        fly, play = fly0, play0
        if music:
            log(f"   Musik: {music.name}")
            if cfg["musik"].get("laenge_nach_musik", True):
                try:
                    m_len = Editor.duration(ffdir / ("ffprobe.exe" if IS_WIN else "ffprobe"), music)
                except Exception:  # noqa: BLE001 – Länge unbekannt: feste Längen
                    m_len = 0.0
                if m_len > 0:
                    body = min(900.0, max(60.0, m_len - float(v["abspann_sekunden"])))
                    fly = round(body * fly0 / (fly0 + play0), 1)
                    play = round(body - fly, 1)
                    log(f"   Länge nach Musik: {m_len / 60:.1f} Min. → Überflug {fly:.0f} s + Gameplay {play:.0f} s")

        g = Game(game_dir, home, w, h, fps, xvfb=not IS_WIN and not _has_display(), ffmpeg_dir=ffdir, log=log)
        # Jede Map soll ein Video bekommen: Klappt die Aufnahme nicht, wird es Stufe für Stufe einfacher versucht.
        # Die Stufen sind nach dem geordnet, was dem Video am wenigsten fehlt.
        error: GameError | None = None
        for step in ("normal", "repariert", "ohne Script", "ohne Bots"):
            if step == "repariert" and ("G_Script" not in str(error) or not fix_script(pk3, info.mapname, game_dir, log)):
                # Nur wenn das Spiel wirklich am Script scheitert: Manche Scripts sind ebenso schief und laufen
                # trotzdem (v2base) – die sollen so gespielt werden, wie ihr Autor sie getestet hat.
                continue
            if step == "ohne Script":
                log("   Neuer Versuch ohne das Script der Map (ohne Missionsziele)")
                empty_script(info.mapname, game_dir)
            if step == "ohne Bots":
                if not has_nav:
                    continue        # die Stufe davor war schon ohne Bots
                log("   Neuer Versuch ohne Bots – stattdessen Detailaufnahmen")
                has_nav, bots = False, 0
            shots, detail = plan_shots(bsp, fps, info.mapname, fly, play, has_nav)
            log(f"   {len(shots)} Kamerafahrten" + (f" + {len(detail)} Detailaufnahmen" if detail else ""))
            cam = [f for s in shots + detail for f in s.frames]
            after = int(play * fps) if has_nav else 0
            demo_seconds = len(cam) / fps + after / fps + 5
            log(f"   Aufnahme läuft ({demo_seconds / (1 if bots else 4) / 60:.1f} Min.) …")
            try:
                g.record(info.mapname, demo_seconds, bots, timescale=1.0 if bots else 4.0)
                error = None
                break
            except GameError as e:
                error = e
                log(f"   Aufnahme fehlgeschlagen: {e}")
        if error:
            raise error
        gpu = g.renderer()
        if gpu:
            soft = any(x in gpu.lower() for x in ("llvmpipe", "softpipe", "software", "gdi generic"))
            log(f"   Grafik: {gpu}" + (" – ohne Grafikkarte (Software), Rendern dauert länger" if soft else ""))
        intro_file = find_intro(base) if v.get("intro", True) else None
        intro_s = Editor.duration(ffdir / ("ffprobe.exe" if IS_WIN else "ffprobe"), intro_file) if intro_file else 0.0
        ffmpeg_bin = ffdir / ("ffmpeg.exe" if IS_WIN else "ffmpeg")
        enc = encoder.detect(ffmpeg_bin, str(v.get("encoder", "auto")), log)
        log("   Rendern …")
        t = time.time()
        raw = g.render("mapvideo", cam, after, f"raw_{info.mapname}", sound=IS_WIN or _has_display(),
                       vcodec=encoder.intermediate(enc))
        if enc != "libx264" and not _video_ok(ffdir, raw):
            # Grafikkarten-Encoder hat beim echten Video versagt (Test bestanden, Video kaputt) → Prozessor
            hint = _ffmpeg_log_tail(raw)
            log(f"   {enc} hat kein gültiges Video erzeugt{': ' + hint if hint else ''} – neuer Versuch mit Prozessor (x264)")
            encoder.mark_broken(ffmpeg_bin, enc)
            enc = "libx264"
            raw = g.render("mapvideo", cam, after, f"raw_{info.mapname}", sound=IS_WIN or _has_display(),
                           vcodec=encoder.intermediate(enc))
        log(f"   Gerendert in {time.time() - t:.0f} s")

        segs, f0 = [], 0
        for s in shots + detail:
            segs.append(Segment(f0, f0 + len(s.frames), s.label, "shot"))
            f0 += len(s.frames)
        if after:
            segs.append(Segment(f0, f0 + after, None, "gameplay"))

        ed = Editor(ffdir / ("ffmpeg.exe" if IS_WIN else "ffmpeg"), ffdir / ("ffprobe.exe" if IS_WIN else "ffprobe"), w, h, fps, log)
        final = out_dir / f"{info.mapname}.mp4"
        log("   Schnitt, Titel, Abspann …")
        t = time.time()
        tries = encoder.finals(ffmpeg_bin, enc, int(v["qualitaet"]), str(v.get("format", "auto")), w, h, log)
        for n, (name, vcodec) in enumerate(tries):
            try:
                ed.build(raw, segs, info.title, info.author, info.mapname, final,
                         music=music,
                         music_volume=float(cfg["musik"]["lautstaerke"]),
                         game_sound=bool(cfg["musik"].get("spielsound", False)) or not music,
                         outro_seconds=float(v["abspann_sekunden"]), vcodec=vcodec,
                         gameplay_label="Bot Gameplay", link=link_short, intro=intro_file)
                if not _video_ok(ffdir, final):
                    raise RuntimeError(f"{name}: Video nicht lesbar")
                break
            except RuntimeError as e:
                # Die Aufnahme ist da und kostet viele Minuten – ein Encoder, der erst beim echten Video
                # versagt, darf sie nicht wertlos machen: mit dem nächsten weiter.
                if n + 1 == len(tries):
                    raise
                encoder.mark_broken(ffmpeg_bin, name)
                reason = (str(e).strip().splitlines() or [""])[-1][:200]
                log(f"   {name} hat beim Schnitt versagt: {reason} – neuer Versuch mit {tries[n + 1][0]}")
        best = max(shots, key=lambda s: len(s.frames) if s.kind == "orbit" else 0)
        shot_png = out_dir / f"{info.mapname}_bild.png"
        ed.frame(raw, sum(len(s.frames) for s in shots[:shots.index(best)]) + len(best.frames) // 2, shot_png)
        raw.unlink(missing_ok=True)
        log(f"   Fertig: {final} (Schnitt {time.time() - t:.0f} s, {final.stat().st_size / 1e6:.0f} MB)")

        yt = cfg["youtube"]
        game_name = wolffiles.GAME_NAMES.get(wf.game if wf and wf.game else "ET", "Wolfenstein: Enemy Territory")
        bots_url = wolffiles.bots_page(info.mapname) if after else None
        tags = list(dict.fromkeys(list(yt["tags"]) + [info.mapname, info.title]))
        fields = {"titel": info.title, "mapname": info.mapname, "spiel": game_name,
                  "autor": info.author or (wf.author if wf else None) or "???",
                  "briefing": info.briefing or f"{info.title} – a map for {game_name}.",
                  "wolffiles_link": link,
                  "bots_zeile": f"\n🤖 Download bot files (Omni-Bot waypoints): {bots_url}" if bots_url else "",
                  "hashtags": " ".join(dict.fromkeys(
                      "#" + "".join(ch for w in t.split() for ch in (w if any(c.isupper() for c in w) else w.capitalize())
                                    if ch.isalnum()) for t in tags)),
                  "kapitel": chapters(intro_s, sum(len(s.frames) for s in shots) / fps,
                                      (after or sum(len(s.frames) for s in detail)) / fps, bool(after),
                                      float(v["abspann_sekunden"])),
                  # alte Platzhalter
                  "autor_zeile": f"\nby {info.author}" if info.author else ""}
        title = yt["titel"].format(**fields)
        desc = yt["beschreibung"].format(**fields)
        thumb_txt = list(split_title(info.title)) + [f"by {fields['autor']}" if fields["autor"] != "???" else f"{info.mapname}.pk3"]
        banner = BANNERS.get(wf.game if wf and wf.game else "ET", "Map")
        thumb = out_dir / f"{info.mapname}.jpg"
        make_thumbnail(base, ed, shot_png, thumb, info.title, thumb_txt, banner, log)
        meta = out_dir / f"{info.mapname}.txt"
        write_meta(meta, title, tags, desc, thumb_txt)
        if yt["hochladen"]:
            if yt.get("vor_upload_pruefen", True):
                log(f"   Bitte prüfen: {meta.name} (Titel, Tags, Beschreibung) und {thumb.name} (Vorschaubild)")
                log("   in „fertig“ nach Wunsch ändern und speichern – dann hier Enter drücken (n + Enter = nicht hochladen).")
                answer = input(tr("   Hochladen? [Enter = ja / n = nein] ")).strip().lower()
                if answer.startswith("n"):
                    log("   Nicht hochgeladen.")
                    results.append(final)
                    continue
                old_thumb = list(thumb_txt)
                title, tags, desc, thumb_txt = read_meta(meta, title, tags, desc, thumb_txt)
                if thumb_txt != old_thumb:
                    make_thumbnail(base, ed, shot_png, thumb, info.title, thumb_txt, banner, log)
                    log("   Vorschaubild mit neuen Texten erstellt")
            from .youtube import upload
            log("   Lade auf YouTube hoch …")
            url = upload(base, final, title, desc, tags, privacy=yt["sichtbarkeit"], thumbnail=thumb,
                         playlist=yt["playlist"] or None, log=log)
            log(f"   YouTube: {url}")
            with open(meta, "a", encoding="utf-8") as f:
                f.write(f"\nYouTube: {url}\n")
        results.append(final)
    # Erst wenn ALLE Maps fertig sind: In einer pk3 können mehrere stecken (battlefield_of_nightmare und …_noon).
    # Früher wurde sie schon nach der ersten gelöscht – die zweite Map fehlte dem Spiel dann, es blieb im Menü stehen.
    for pk3 in pk3s:
        try:
            pk3.unlink(missing_ok=True)
        except OSError:
            pass        # noch gesperrt: clean_game räumt vor der nächsten Map auf
    return results


def _ts(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def chapters(intro: float, flyover: float, second: float, bots: bool, outro: float) -> str:
    """YouTube-Kapitel: erstes bei 0:00, jedes mind. 10 s – zu kurze werden mit dem Nachbarn zusammengelegt."""
    parts = [("Intro", intro), ("Flyover", flyover), ("Bot gameplay" if bots else "Detail shots", second), ("Outro", outro)]
    parts = [p for p in parts if p[1] >= 0.5]
    merged: list[list] = []
    for name, dur in parts:
        if merged and merged[-1][1] < 10:          # Vorgänger zu kurz → zusammenlegen
            merged[-1] = [merged[-1][0] + " & " + name.lower(), merged[-1][1] + dur]
        elif merged and dur < 10:                  # dieses zu kurz → an den Vorgänger hängen
            merged[-1][1] += dur
        else:
            merged.append([name, dur])
    lines, t = [], 0.0
    for name, dur in merged:
        lines.append(f"{_ts(t)} {name}")
        t += dur
    return "\n".join(lines)


def find_intro(base: Path) -> Path | None:
    own = base / "vorlage" / "intro.mp4"
    if own.exists():
        return own
    bundled = Path(__file__).parent / "assets" / "intro.mp4"
    return bundled if bundled.exists() else None


BANNERS = {"ET": "Enemy Territory Map", "RtCW": "RtCW Map", "ET Quake Wars": "ET: Quake Wars Map",
           "True Combat Elite": "TC: Elite Map", "ETFortress": "ET: Fortress Map"}


def make_thumbnail(base: Path, ed: Editor, shot: Path, out: Path, title: str, texts: list[str], banner: str, log) -> Path:
    """Vorschaubild aus der PSD-Vorlage (Ordner „vorlage“ oder mitgeliefert), sonst einfache Variante."""
    tpl = find_template(base)
    if tpl:
        try:
            from PIL import Image
            PsdTemplate(tpl, base).render(Image.open(shot), texts[0], texts[1], texts[2], banner, out)
            return out
        except Exception as e:  # noqa: BLE001
            log(f"   PSD-Vorlage nicht nutzbar ({e}) – einfaches Vorschaubild")
    return ed.thumbnail_from(shot, title, out)


def write_meta(path: Path, title: str, tags: list[str], desc: str, thumb: list[str] | None = None) -> None:
    th = f"Vorschaubild: {' | '.join(thumb)}\n" if thumb else ""
    path.write_text(f"Titel: {title}\nTags: {', '.join(tags)}\n{th}Beschreibung:\n{desc}\n", encoding="utf-8")


def read_meta(path: Path, title: str, tags: list[str], desc: str, thumb: list[str] | None = None):
    """Vom Nutzer bearbeitete Angaben zurücklesen (Format wie write_meta)."""
    text = path.read_text(encoding="utf-8-sig")
    head, _, body = text.partition("Beschreibung:")
    for line in head.splitlines():
        key, _, val = line.partition(":")
        if key.strip().lower() == "titel" and val.strip():
            title = val.strip()
        elif key.strip().lower() == "tags":
            tags = [t.strip() for t in val.split(",") if t.strip()]
        elif key.strip().lower() == "vorschaubild" and thumb is not None:
            parts = [p.strip() for p in val.split("|")]
            thumb = (parts + ["", "", ""])[:3]
    if body.strip():
        desc = body.strip("\n").split("\nYouTube: ")[0].strip()
    if thumb is None:
        return title, tags, desc
    return title, tags, desc, thumb


def _video_ok(ffdir: Path, video: Path) -> bool:
    try:
        return Editor.duration(ffdir / ("ffprobe.exe" if IS_WIN else "ffprobe"), video) > 1.0
    except Exception:  # noqa: BLE001
        return False


def _ffmpeg_log_tail(video: Path) -> str:
    """Letzte Fehlerzeile aus dem ffmpeg-Log, das ET:Legacy neben das Video schreibt."""
    try:
        lines = [l.strip() for l in Path(str(video) + "-log.txt").read_text(encoding="utf-8", errors="replace").splitlines()
                 if l.strip() and not l.startswith(("frame=", "  "))]
        return lines[-1][:200] if lines else ""
    except OSError:
        return ""


def _has_display() -> bool:
    import os
    if os.environ.get("MAPVIDEO_XVFB") == "1":
        return False  # unsichtbar rendern (Linux, Xvfb)
    return IS_WIN or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Wolffiles Map-Video")
    ap.add_argument("--einmal", action="store_true", help="Ordner input einmal abarbeiten und beenden")
    ap.add_argument("--ohne-upload", action="store_true", help="Nicht auf YouTube hochladen")
    ap.add_argument("--wolffiles", action="append", default=[], metavar="MAP",
                    help="Map von Wolffiles laden und verarbeiten (Mapname, Link oder Slug), mehrfach möglich")
    ap.add_argument("--neueste", type=int, default=0, metavar="N", help="Die N neuesten ET-Maps von Wolffiles verarbeiten")
    ap.add_argument("dateien", nargs="*", help="pk3/zip direkt angeben (statt Ordner input)")
    args = ap.parse_args()

    base = base_dir()
    for d in ("input", "fertig", "musik", "daten"):
        (base / d).mkdir(exist_ok=True)
    cfg = load_config(base)
    log = Log(base / "daten" / "mapvideo.log")
    log(f"Wolffiles Map-Video {__version__} – Ordner: {base}")
    if args.ohne_upload:
        cfg["youtube"]["hochladen"] = False

    def run(files: list[Path]) -> None:
        for f in files:
            log(f"Neue Datei: {f.name}")
            try:
                process(f, base, cfg, log)
                if f.parent == base / "input":
                    (base / "input" / "erledigt").mkdir(exist_ok=True)
                    shutil.move(str(f), str(base / "input" / "erledigt" / f.name))
            except Exception as e:  # noqa: BLE001
                log(f"FEHLER bei {f.name}: {e}")
                with open(base / "daten" / "mapvideo.log", "a", encoding="utf-8") as fh:
                    fh.write(traceback.format_exc())
                if f.parent == base / "input":
                    (base / "input" / "fehler").mkdir(exist_ok=True)
                    shutil.move(str(f), str(base / "input" / "fehler" / f.name))

    if args.wolffiles or args.neueste:
        todo = [wolffiles.find(t) or t for t in args.wolffiles]
        if args.neueste:
            todo += wolffiles.latest_maps(args.neueste)
        files = []
        for f in todo:
            if isinstance(f, str):
                log(f"Auf Wolffiles nicht gefunden: {f}")
                continue
            files.append(wolffiles.download(f, base / "input", log))
        run(files)
        return 0
    if args.dateien:
        run([Path(p) for p in args.dateien])
        return 0
    log("Lege .pk3- oder .zip-Dateien in den Ordner „input“. Beenden mit Strg+C.")
    seen: dict[Path, float] = {}
    try:
        while True:
            files = sorted(p for p in (base / "input").iterdir()
                           if p.is_file() and p.suffix.lower() in (".pk3", ".zip"))
            ready = []
            for p in files:
                size = p.stat().st_size
                if seen.get(p) == size:  # Datei ist fertig kopiert
                    ready.append(p)
                seen[p] = size
            run(ready)
            for p in ready:
                seen.pop(p, None)
            if args.einmal and not files:
                break
            time.sleep(3)
    except KeyboardInterrupt:
        log("Beendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
