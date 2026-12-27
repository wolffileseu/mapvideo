# Wolffiles Map-Video

Aus einer Wolfenstein: Enemy Territory Map (.pk3) automatisch ein YouTube-Video machen:
Titel, Kamerafahrten über die Map, Gameplay mit Omni-Bots, Abspann mit Wolffiles-Link, Upload.

- Windows: `WolffilesMapVideo-windows.zip` aus den Releases, Anleitung in `ANLEITUNG.txt`
- Entwicklung: `python -m mapvideo` (Linux: `MAPVIDEO_XVFB=1` rendert unsichtbar mit Xvfb)

Aufbau: `bsp.py` (Map-Geometrie), `camera.py` (Kamerafahrten), `game.py` (ET:Legacy steuern:
Demo mit Bots aufnehmen, per freecam + video-pipe rendern), `video.py` (Schnitt mit ffmpeg),
`wolffiles.py` (Wolffiles-API), `youtube.py` (Upload).
