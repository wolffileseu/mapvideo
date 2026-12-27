# Intro neu bauen

1. `intro_scene.py` + `logo_vec.svg` in Blender rendern (`blender -b -P intro_scene.py -- full`) → `wolffiles_intro.mp4` (= raw.mp4, 9 s).
2. Auf den Musiktrack zeitlich anpassen (Suno „Onslaught“, 10,28 s, Einschlag 2,16 s):
   `ffmpeg -i raw.mp4 -filter_complex "[0:v]trim=0:3.0,setpts=(PTS-STARTPTS)*0.72[a];[0:v]trim=3.0:9.0,setpts=(PTS-STARTPTS)*1.3533,minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1[b];[a][b]concat=n=2:v=1,fps=60[v]" -map "[v]" -c:v libx264 -crf 12 retimed.mp4`
3. `overlay_final.py` legt Texte, Kinobalken, Vignette und Ton (`suno.mp3`) darüber → `intro.mp4` → `mapvideo/assets/intro.mp4`.

`beat.py` ist der frühere synthetische Beat (nicht mehr benutzt).
