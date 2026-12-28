"""Schnellsten verfügbaren H.264-Encoder finden: NVIDIA (NVENC), Intel (QSV, auch iGPU),
AMD (AMF) – sonst x264 auf dem Prozessor."""
from __future__ import annotations

import subprocess
from pathlib import Path

# Encoder → (Zwischenstand beim Rendern, Endfassung)
PROFILES = {
    "h264_nvenc": ("-c:v h264_nvenc -preset p4 -rc vbr -cq 14 -b:v 0 -pix_fmt yuv420p",
                   "-c:v h264_nvenc -preset p6 -tune hq -rc vbr -cq {q} -b:v 0 -spatial-aq 1 -pix_fmt yuv420p"),
    "h264_qsv": ("-c:v h264_qsv -preset faster -global_quality 16 -pix_fmt nv12",
                 "-c:v h264_qsv -preset slower -global_quality {q} -look_ahead 1 -pix_fmt nv12"),
    "h264_amf": ("-c:v h264_amf -quality speed -rc cqp -qp_i 14 -qp_p 16 -pix_fmt yuv420p",
                 "-c:v h264_amf -quality quality -rc cqp -qp_i {q} -qp_p {q2} -pix_fmt yuv420p"),
    "libx264": ("-c:v libx264 -preset ultrafast -crf 12 -pix_fmt yuv420p",
                "-c:v libx264 -preset medium -crf {q} -pix_fmt yuv420p"),
}

# H.265 für die Endfassung, vom selben Hersteller wie der gefundene H.264-Encoder. Bei gleicher Qualität deutlich
# kleiner, also schneller hochgeladen. Nur mit Grafikkarte: Auf dem Prozessor dauert H.265 ein Vielfaches.
# Die Zahl für die Qualität bedeutet bei H.265 mehr Qualität als bei H.264 – ohne HEVC_OFFSET würde das Video
# besser als nötig statt kleiner. "hvc1" ist die Kennung, die Apple-Geräte zum Abspielen brauchen.
HEVC = {
    "h264_nvenc": ("hevc_nvenc", "-c:v hevc_nvenc -preset p6 -tune hq -rc vbr -cq {q} -b:v 0 -spatial-aq 1 -pix_fmt yuv420p -tag:v hvc1"),
    "h264_qsv": ("hevc_qsv", "-c:v hevc_qsv -preset slower -global_quality {q} -pix_fmt nv12 -tag:v hvc1"),
    "h264_amf": ("hevc_amf", "-c:v hevc_amf -quality quality -rc cqp -qp_i {q} -qp_p {q2} -pix_fmt yuv420p -tag:v hvc1"),
}
HEVC_OFFSET = 3

_cache: dict[str, str] = {}
_broken: set[str] = set()


def mark_broken(ffmpeg: Path, enc: str) -> None:
    """Encoder für den Rest der Sitzung nicht mehr wählen."""
    _broken.add(enc)
    for k in [k for k, v in _cache.items() if v == enc]:
        del _cache[k]


def detect(ffmpeg: Path, wanted: str = "auto", log=print) -> str:
    """Erster Hardware-Encoder, der wirklich kodiert (Treiber vorhanden), sonst libx264."""
    key = f"{ffmpeg}|{wanted}"
    if key in _cache:
        return _cache[key]
    candidates = [wanted] if wanted not in ("auto", "") else ["h264_nvenc", "h264_qsv", "h264_amf"]
    chosen = "libx264"
    for enc in candidates:
        if enc == "libx264":
            break
        if enc in _broken:
            continue
        try:
            r = subprocess.run([str(ffmpeg), "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
                                "testsrc2=s=1920x1080:r=60:d=1", *PROFILES[enc][0].split(), "-f", "null", "-"],
                               capture_output=True, timeout=30)
            if r.returncode == 0:
                chosen = enc
                break
            err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
            err = [l for l in err if "Nothing was written" not in l and "Conversion failed" not in l] or err
            if err:
                log(f"   {enc} nicht nutzbar: {err[0][:200]}")
        except (subprocess.SubprocessError, OSError, KeyError):
            continue
    names = {"h264_nvenc": "NVIDIA NVENC", "h264_qsv": "Intel Quick Sync", "h264_amf": "AMD AMF", "libx264": "Prozessor (x264)"}
    log(f"   Video-Encoder: {names.get(chosen, chosen)}")
    _cache[key] = chosen
    return chosen


def finals(ffmpeg: Path, enc: str, quality: int, wanted: str = "auto", width: int = 1920, height: int = 1080,
           log=print) -> list[tuple[str, str]]:
    """Endfassung: (Name, ffmpeg-Optionen) in der Reihenfolge, in der sie versucht werden.

    Zuerst H.265, wenn die Grafikkarte es in der Größe des Videos wirklich kodiert, dann H.264 mit der
    Grafikkarte, zuletzt der Prozessor. wanted = "h264" lässt H.265 weg."""
    todo = []
    if enc in HEVC and str(wanted).lower() not in ("h264", "h.264") and HEVC[enc][0] not in _broken:
        name, opts = HEVC[enc]
        opts = opts.format(q=quality + HEVC_OFFSET, q2=quality + HEVC_OFFSET + 2)
        key = f"{ffmpeg}|{name}|{width}x{height}"
        if key not in _cache:
            try:
                r = subprocess.run([str(ffmpeg), "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
                                    f"testsrc2=s={width}x{height}:r=60:d=1", *opts.split(), "-f", "null", "-"],
                                   capture_output=True, timeout=60)
                ok = r.returncode == 0
            except (subprocess.SubprocessError, OSError):
                ok = False
            _cache[key] = "ja" if ok else "nein"
            log("   Format: H.265 (kleinere Datei, schnellerer Upload)" if ok
                else "   Format: H.264 (die Grafikkarte kann kein H.265)")
        if _cache[key] == "ja":
            todo.append((name, opts))
    todo.append((enc, final(enc, quality)))
    if enc != "libx264":
        todo.append(("libx264", final("libx264", quality)))
    return todo


def intermediate(enc: str) -> str:
    return PROFILES[enc][0]


def final(enc: str, quality: int) -> str:
    return PROFILES[enc][1].format(q=quality, q2=quality + 2)
