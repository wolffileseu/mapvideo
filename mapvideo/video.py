"""Schnitt mit ffmpeg: Blenden zwischen den Fahrten, Titel, Einblendungen, Abspann, Musik."""
from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"


@dataclass
class Segment:
    start: int          # erstes Bild im Roh-Video
    end: int            # erstes Bild danach
    label: str | None   # Einblendung unten links (z. B. Missionsziel)
    kind: str           # shot / gameplay


def _p(path: Path) -> str:
    """Pfad für ffmpeg-Filter (Windows: C\\:/… und in Hochkommas)."""
    s = str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return f"'{s}'"


def probe(ffprobe: Path, video: Path) -> dict:
    out = subprocess.run([str(ffprobe), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


class Editor:
    def __init__(self, ffmpeg: Path, ffprobe: Path, width: int, height: int, fps: int, log=print):
        self.ffmpeg, self.ffprobe = ffmpeg, ffprobe
        self.w, self.h, self.fps = width, height, fps
        self.log = log
        self.font = ASSETS / "DejaVuSans-Bold.ttf"
        self.font_light = ASSETS / "DejaVuSans.ttf"
        self.tmp = Path(tempfile.mkdtemp(prefix="mapvideo-"))
        self._n = 0

    def _text(self, s: str) -> Path:
        self._n += 1
        f = self.tmp / f"t{self._n}.txt"
        f.write_text(s, encoding="utf-8")
        return f

    def _draw(self, text: str, size: float, x: str, y: str, t0: float, t1: float, bold: bool = True,
              fade: float = 0.5, color: str = "white", box: bool = False) -> str:
        size_px = int(self.h * size)
        alpha = (f"if(lt(t,{t0}),0,if(lt(t,{t0 + fade}),(t-{t0})/{fade},"
                 f"if(lt(t,{t1 - fade}),1,if(lt(t,{t1}),({t1}-t)/{fade},0))))")
        opts = [
            f"fontfile={_p(self.font if bold else self.font_light)}", f"textfile={_p(self._text(text))}",
            f"fontsize={size_px}", f"fontcolor={color}", f"x={x}", f"y={y}", f"alpha='{alpha}'",
            f"shadowcolor=black@0.7", f"shadowx={max(1, size_px // 18)}", f"shadowy={max(1, size_px // 18)}",
        ]
        if box:
            opts += ["box=1", "boxcolor=black@0.45", f"boxborderw={max(6, size_px // 3)}"]
        return "drawtext=" + ":".join(opts)

    def build(self, raw: Path, segments: list[Segment], title: str, author: str | None, mapname: str,
              out: Path, music: Path | None = None, music_volume: float = 0.22, game_sound: bool = True, outro_seconds: float = 6.0,
              gameplay_label: str = "Gameplay", vcodec: str = "-c:v libx264 -preset medium -crf 19 -pix_fmt yuv420p",
              link: str = "wolffiles.eu", intro: Path | None = None) -> Path:
        info = probe(self.ffprobe, raw)
        has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
        fps = self.fps
        lines: list[str] = []
        labels_v, labels_a = [], []
        fd = 0.35  # Blende je Schnitt (Sekunden)

        for i, seg in enumerate(segments):
            dur = (seg.end - seg.start) / fps
            chain = [f"[0:v]trim=start_frame={seg.start}:end_frame={seg.end}", "setpts=PTS-STARTPTS",
                     f"fade=t=in:st=0:d={fd}", f"fade=t=out:st={max(0.0, dur - fd):.3f}:d={fd}"]
            if i == 0:
                # Titel auf der Eröffnungsfahrt
                chain.append(self._draw("WOLFENSTEIN: ENEMY TERRITORY", 0.028, "(w-text_w)/2", "h*0.36", 0.6, min(dur, 7.0) - 0.3,
                                        bold=False, color="0xd8c8a0"))
                chain.append(self._draw(title, 0.075, "(w-text_w)/2", "h*0.42", 0.9, min(dur, 7.0)))
                if author:
                    chain.append(self._draw(f"by {author}", 0.032, "(w-text_w)/2", "h*0.53", 1.3, min(dur, 7.0), bold=False))
            label = seg.label or (gameplay_label if seg.kind == "gameplay" else None)
            if label and dur > 3:
                chain.append(self._draw(label, 0.034, "w*0.05", "h*0.84", 0.6, min(dur - 0.6, 5.5), box=True))
            lines.append(",".join(chain) + f"[v{i}]")
            labels_v.append(f"[v{i}]")
            if has_audio:
                lines.append(f"[0:a]atrim=start={seg.start / fps:.4f}:end={seg.end / fps:.4f},asetpts=PTS-STARTPTS,"
                             f"afade=t=in:st=0:d={fd},afade=t=out:st={max(0.0, dur - fd):.3f}:d={fd}[a{i}]")
            else:
                lines.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur:.4f}[a{i}]")
            labels_a.append(f"[a{i}]")

        # Abspann
        k = len(segments)
        o = outro_seconds
        lines.append(
            f"color=c=0x101010:s={self.w}x{self.h}:r={fps}:d={o},format=yuv420p,"
            + self._draw(title, 0.06, "(w-text_w)/2", "h*0.38", 0.3, o - 0.2) + ","
            + self._draw(f"Map: {mapname}.pk3", 0.03, "(w-text_w)/2", "h*0.49", 0.6, o - 0.2, bold=False) + ","
            + self._draw("Download", 0.03, "(w-text_w)/2", "h*0.57", 0.9, o - 0.2, bold=False, color="0xf0c040") + ","
            + self._draw(link, 0.045, "(w-text_w)/2", "h*0.62", 1.0, o - 0.2, color="0xf0c040")
            + f",fade=t=in:st=0:d=0.5,fade=t=out:st={o - 0.6}:d=0.6[v{k}]")
        lines.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={o}[a{k}]")
        labels_v.append(f"[v{k}]")
        labels_a.append(f"[a{k}]")

        inter = "".join(v + a for v, a in zip(labels_v, labels_a))
        lines.append(f"{inter}concat=n={k + 1}:v=1:a=1[cv][ca]")
        # Wasserzeichen
        lines.append("[cv]" + self._draw("wolffiles.eu", 0.022, "w-text_w-w*0.025", "h-text_h-h*0.03", 0, 10 ** 6, fade=0.01,
                                         color="white@0.55") + "[mv]")
        total = sum((s.end - s.start) / fps for s in segments) + o
        inputs = ["-i", str(raw)]
        if music:
            inputs += ["-stream_loop", "-1", "-i", str(music)]
            if not game_sound:
                # Nur Musik: Spielton stumm, Musik in voller Lautstärke
                lines.append("[ca]volume=0[cq]")
                music_volume = 0.9
            lines.append(f"[1:a]volume={music_volume},afade=t=in:st=0:d=2,afade=t=out:st={max(0, total - 4):.2f}:d=4,"
                         f"atrim=duration={total:.3f}[mus]")
            lines.append(("[ca]" if game_sound else "[cq]") + "[mus]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[ma]")
        else:
            lines.append("[ca]anull[ma]")
        if intro and intro.exists():
            # Wolffiles-Intro vorn dran (eigener Ton, ohne Wasserzeichen)
            n = 2 if music else 1
            ii = probe(self.ffprobe, intro)
            idur = float(ii["format"]["duration"])
            inputs += ["-i", str(intro)]
            lines.append(f"[{n}:v]scale={self.w}:{self.h}:force_original_aspect_ratio=decrease,"
                         f"pad={self.w}:{self.h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[iv]")
            if any(st.get("codec_type") == "audio" for st in ii["streams"]):
                lines.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={idur:.3f}[ia]")
            else:
                lines.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={idur:.3f}[ia]")
            lines.append("[mv]format=yuv420p[mv2]")
            lines.append("[iv][ia][mv2][ma]concat=n=2:v=1:a=1[vout][aout]")
        else:
            lines.append("[mv]null[vout]")
            lines.append("[ma]anull[aout]")

        script = self.tmp / "filter.txt"
        script.write_text(";\n".join(lines), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(self.ffmpeg), "-v", "error", "-y", *inputs, "-/filter_complex", str(script),
               "-map", "[vout]", "-map", "[aout]", *vcodec.split(), "-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg-Schnitt fehlgeschlagen: " + r.stderr[-2000:])
        return out

    @staticmethod
    def duration(ffprobe: Path, f: Path) -> float:
        return float(probe(ffprobe, f)["format"]["duration"])

    def frame(self, raw: Path, frame: int, out: Path) -> Path:
        """Ein Bild aus dem Rohvideo (ohne Einblendungen) als PNG."""
        subprocess.run([str(self.ffmpeg), "-v", "error", "-y", "-i", str(raw), "-vf", f"select='eq(n\\,{frame})'",
                        "-frames:v", "1", str(out)], check=True, capture_output=True)
        return out

    def thumbnail_from(self, image: Path, title: str, out: Path) -> Path:
        vf = ("scale=1280:720,"
              + self._draw(title, 0.11, "(w-text_w)/2", "h*0.70", 0, 10 ** 6, fade=0.01, box=True)
              + "," + self._draw("Wolfenstein: Enemy Territory", 0.05, "(w-text_w)/2", "h*0.08", 0, 10 ** 6, fade=0.01,
                                 color="0xf0c040"))
        subprocess.run([str(self.ffmpeg), "-v", "error", "-y", "-i", str(image), "-vf", vf, "-frames:v", "1", "-q:v", "2", str(out)],
                       check=True, capture_output=True)
        return out
