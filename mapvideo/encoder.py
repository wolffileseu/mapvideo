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


def intermediate(enc: str) -> str:
    return PROFILES[enc][0]


def final(enc: str, quality: int) -> str:
    return PROFILES[enc][1].format(q=quality, q2=quality + 2)
