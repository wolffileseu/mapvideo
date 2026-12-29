"""Sprache der Programm-Ausgaben (Deutsch/Englisch).

Die Meldungen im Code sind deutsch; bei sprache = "en" übersetzt tr() jede Zeile
über die Regeln unten (Reihenfolge zählt, erste passende Regel gewinnt je Muster).
"""
from __future__ import annotations

import re

LANG = "de"

# (Muster, Ersatz) – Muster als regulärer Ausdruck, Gruppen \1 \2 … werden übernommen
_RULES: list[tuple[str, str]] = [
    (r"Wolffiles Map-Video (\S+) – Ordner: (.+)", r"Wolffiles Map-Video \1 – folder: \2"),
    (r"Lege \.pk3- oder \.zip-Dateien in den Ordner „input“\. Beenden mit Strg\+C\.",
     "Drop .pk3 or .zip files into the „input“ folder. Quit with Ctrl+C."),
    (r"^Neue Datei: (.+)", r"New file: \1"),
    (r"^FEHLER bei (.+?): ", r"ERROR with \1: "),
    (r"^Beendet\.", "Stopped."),
    (r"Auf Wolffiles nicht gefunden: (.+)", r"Not found on Wolffiles: \1"),
    (r"Lade ffmpeg \(einmalig\) …", "Downloading ffmpeg (once) …"),
    (r"Lade ET:Legacy \(einmalig\) …", "Downloading ET: Legacy (once) …"),
    (r"Lade pak(\d)\.pk3 \(Original-Daten von Enemy Territory\) …", r"Downloading pak\1.pk3 (original Enemy Territory data) …"),
    (r"ET:Legacy ist eingerichtet\.", "ET: Legacy is set up."),
    (r"Wegpunkte übernommen: (.+)", r"Waypoints added: \1"),
    (r"^Map (\S+) – „(.*)“ von (.+)$", r"Map \1 – „\2“ by \3"),
    (r"Auf Wolffiles nicht gefunden – Link auf die Startseite", "Not found on Wolffiles – linking to the home page"),
    (r"Wegpunkte gefunden – Bots spielen mit", "Waypoints found – bots will play"),
    (r"Keine Wegpunkte – statt Bot-Gameplay gibt es Detailaufnahmen", "No waypoints – detail shots instead of bot gameplay"),
    (r"Bot-Wegpunkte von Wolffiles: ", "Bot waypoints from Wolffiles: "),
    (r"Wegpunkte von Wolffiles nicht ladbar: ", "Could not load waypoints from Wolffiles: "),
    (r"Von Wolffiles geladen: ", "Downloaded from Wolffiles: "),
    (r"^(\s*)Musik: ", r"\1Music: "),
    (r"Länge nach Musik: ([\d.]+) Min\. → Überflug (\d+) s \+ Gameplay (\d+) s",
     r"Length from music: \1 min → flyover \2 s + gameplay \3 s"),
    (r"(\d+) Kamerafahrten", r"\1 camera paths"),
    (r"(\d+) Detailaufnahmen", r"\1 detail shots"),
    (r"Aufnahme läuft \(([\d.]+) Min\.\) …", r"Recording (\1 min) …"),
    (r"Grafik: ", "Graphics: "),
    (r" – ohne Grafikkarte \(Software\), Rendern dauert länger", " – no graphics card (software), rendering takes longer"),
    (r"(\S+) hat kein gültiges Video erzeugt", r"\1 produced no valid video"),
    (r" – neuer Versuch mit Prozessor \(x264\)", " – retrying with the CPU (x264)"),
    (r"(\S+) nicht nutzbar: ", r"\1 not usable: "),
    (r"Video-Encoder: Prozessor \(x264\)", "Video encoder: CPU (x264)"),
    (r"Video-Encoder: ", "Video encoder: "),
    (r"Format: H\.265 \(kleinere Datei, schnellerer Upload\)", "Format: H.265 (smaller file, faster upload)"),
    (r"Format: H\.264 \(die Grafikkarte kann kein H\.265\)", "Format: H.264 (the graphics card cannot do H.265)"),
    (r"(\S+) hat beim Schnitt versagt: (.*) – neuer Versuch mit ", r"\1 failed while editing: \2 – retrying with "),
    (r"Video nicht lesbar", "video not readable"),
    (r"Rendern …", "Rendering …"),
    (r"Gerendert in (\d+) s", r"Rendered in \1 s"),
    (r"Schnitt, Titel, Abspann …", "Editing, titles, outro …"),
    (r"Fertig: (.+) \(Schnitt (\d+) s, (\d+) MB\)", r"Done: \1 (editing \2 s, \3 MB)"),
    (r"Bitte prüfen: (\S+) \(Titel, Tags, Beschreibung\) und (\S+) \(Vorschaubild\)",
     r"Please check: \1 (title, tags, description) and \2 (thumbnail)"),
    (r"in „fertig“ nach Wunsch ändern und speichern – dann hier Enter drücken \(n \+ Enter = nicht hochladen\)\.",
     "edit and save them in „fertig“ if you like – then press Enter here (n + Enter = don't upload)."),
    (r"Hochladen\? \[Enter = ja / n = nein\] ", "Upload? [Enter = yes / n = no] "),
    (r"Nicht hochgeladen\.", "Not uploaded."),
    (r"Vorschaubild mit neuen Texten erstellt", "Thumbnail recreated with the new texts"),
    (r"Lade auf YouTube hoch …", "Uploading to YouTube …"),
    (r"Upload: (\d+) %", r"Upload: \1 %"),
    (r"Vorschaubild nicht gesetzt \(Kanal muss dafür bestätigt sein\): ", "Thumbnail not set (channel must be verified): "),
    (r"Playlist nicht ergänzt: ", "Not added to playlist: "),
    (r"PSD-Vorlage nicht nutzbar \((.*)\) – einfaches Vorschaubild", r"PSD template not usable (\1) – simple thumbnail"),
    # Fehlermeldungen
    (r"Keine freie Kameraposition gefunden – Map ungewöhnlich aufgebaut\?", "No free camera position found – unusual map layout?"),
    (r"ET:Legacy wurde beim Laden der Map beendet", "ET: Legacy quit while loading the map"),
    (r"Map lädt nicht \(Zeitüberschreitung\)", "Map does not load (timeout)"),
    (r"ET:Legacy wurde vor der Aufnahme beendet", "ET: Legacy quit before recording"),
    (r"Aufnahme startet nicht – Spieler kommt nicht in die Map", "Recording does not start – player cannot enter the map"),
    (r"ET:Legacy wurde während der Aufnahme beendet", "ET: Legacy quit during recording"),
    (r"Keine Demo aufgenommen", "No demo recorded"),
    (r"Rendern dauerte zu lange", "Rendering took too long"),
    (r"Kein Video entstanden", "No video was created"),
    (r"ffmpeg-Schnitt fehlgeschlagen: ", "ffmpeg editing failed: "),
    (r"ET:Legacy-Download nicht gefunden – bitte etlegacy\.com prüfen", "ET: Legacy download not found – please check etlegacy.com"),
    (r"YouTube-Bibliotheken fehlen: ", "YouTube libraries missing: "),
    (r"client_secret\.json fehlt in (.+) – siehe ANLEITUNG\.txt, Abschnitt YouTube",
     r"client_secret.json missing in \1 – see GUIDE.txt, section YouTube"),
    (r"Browser öffnet sich zur YouTube-Anmeldung …", "Your browser opens for the YouTube sign-in …"),
    (r"Fertig – du kannst dieses Fenster schließen\.", "Done – you can close this window."),
    (r"Interner Fehler: ", "Internal error: "),
    (r"ET:Legacy kann die Map nicht laden", "ET: Legacy cannot load the map"),
    (r"Neuer Versuch ohne das Script der Map \(ohne Missionsziele\)", "Trying again without the map script (no objectives)"),
    (r"Neuer Versuch ohne Bots – stattdessen Detailaufnahmen", "Trying again without bots – detail shots instead"),
    (r"Aufnahme fehlgeschlagen: ", "Recording failed: "),
    (r"In der Datei ist keine Map \(\.bsp\) – vielleicht nur ein Zusatz zu einer Map", "There is no map (.bsp) in this file – maybe it is only an add-on for a map"),
    (r"Das Script der Map hat einen Klammerfehler – für das Video repariert", "The map script has a bracket error – repaired for the video"),
    (r"Ein altes ET:Legacy lief noch im Hintergrund – beendet", "An old ET: Legacy was still running in the background – stopped"),
    (r"Ein altes ET:Legacy läuft noch und lässt sich nicht beenden – bitte im Task-Manager etl\.exe beenden oder den PC neu starten",
     "An old ET: Legacy is still running and cannot be stopped – please end etl.exe in the Task Manager or restart the PC"),
    (r"\(Log: ", "(log: "),
]
_COMPILED = [(re.compile(p), r) for p, r in _RULES]


def set_lang(lang: str) -> None:
    global LANG
    LANG = "en" if str(lang).lower().startswith("en") else "de"


def tr(text: str) -> str:
    if LANG != "en":
        return text
    for rx, rep in _COMPILED:
        text = rx.sub(rep, text)
    return text
