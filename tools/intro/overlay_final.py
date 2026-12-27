import subprocess
FF = "/tmp/claude-1000/s/890678948495/scratchpad/etl/dl/ffmpeg-master-latest-linux64-gpl/bin/ffmpeg"
FD = "/tmp/claude-1000/s/890678948495/scratchpad/psd/fonts/"
FB, FR = FD + "BarlowCondensed-SemiBold.ttf", FD + "BarlowCondensed-Regular.ttf"
W, H = 1920, 1080
G = "0xf0c040"


def txt(text, size, y, t0, t1, font=FB, color="white", pop=True, spacing=0):
    fi, fo = 0.18, 0.2
    alpha = f"if(lt(t,{t0}+{fi}),(t-{t0})/{fi},if(gt(t,{t1}-{fo}),({t1}-t)/{fo},1))"
    fs = f"{size*H:.1f}*(1+0.18*max(0,1-(t-{t0})/0.2))" if pop else f"{size*H:.1f}"
    text = text.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")
    return (f"drawtext=fontfile='{font}':text='{text}':fontsize='{fs}':fontcolor={color}:"
            f"x=(w-text_w)/2:y={y}*h-text_h/2:alpha='{alpha}':enable='between(t,{t0},{t1})':"
            f"shadowcolor=black@0.85:shadowx=0:shadowy=3")


parts = [
    txt("OVER 7,500 FILES", 0.085, 0.66, 2.6, 4.4),
    txt("OVER 4,500 MAPS", 0.085, 0.77, 3.68, 4.4, color=G),
    txt("THE COMMUNITY FOR", 0.042, 0.62, 4.45, 6.0, font=FR, color=G, pop=False),
    txt("WOLFENSTEIN: ENEMY TERRITORY", 0.085, 0.71, 4.48, 6.0),
    txt("RETURN TO CASTLE WOLFENSTEIN  &  MORE", 0.05, 0.80, 5.42, 6.0, font=FR),
    txt("FILE ARCHIVE", 0.068, 0.63, 6.16, 8.3), txt("SERVER TRACKER", 0.068, 0.70, 6.57, 8.3, color=G),
    txt("SERVER BROWSER", 0.068, 0.77, 7.43, 8.3), txt("WAYBACK ARCHIVE", 0.068, 0.84, 7.76, 8.3, color=G),
    txt("YOUR FILES RESOURCE", 0.06, 0.72, 8.4, 10.3, font=FR, pop=False),
]
BH = int(H * 0.12)
k = "max(0,min(1,(2.16-t)/0.3))"
fc = (f"[0:v]vignette=PI/5[base];color=black:s={W}x{BH}:r=60[bt];color=black:s={W}x{BH}:r=60[bb];"
      f"[base][bt]overlay=x=0:y='-{BH}*(1-{k})':eval=frame:shortest=1[b1];"
      f"[b1][bb]overlay=x=0:y='{H}-{BH}*{k}':eval=frame:shortest=1,"
      + ",".join(parts) + ",fade=t=in:st=0:d=0.5,fade=t=out:st=9.8:d=0.48,format=yuv420p[v]")
subprocess.run([FF, "-v", "error", "-y", "-i", "retimed.mp4", "-i", "suno.mp3",
                "-filter_complex", fc, "-map", "[v]", "-map", "1:a", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st=9.9:d=0.38", "-ar", "48000", "-t", "10.28", "-c:v", "libx264", "-preset", "slow", "-crf", "14",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "intro.mp4"], check=True)
