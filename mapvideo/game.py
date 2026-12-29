"""ET:Legacy fernsteuern: Demo mit Bots aufnehmen und Demo als Video rendern."""
from __future__ import annotations

import os
import platform
import socket
import subprocess
import time
from pathlib import Path

IS_WIN = platform.system() == "Windows"


def prefer_dgpu(exe: Path) -> bool:
    """Windows: Programm auf „Hohe Leistung“ (dedizierte Grafikkarte) stellen – derselbe Eintrag,
    den Einstellungen → System → Anzeige → Grafik schreibt. Auf Laptops sonst oft die iGPU."""
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences") as k:
            winreg.SetValueEx(k, str(exe.resolve()), 0, winreg.REG_SZ, "GpuPreference=2;")
        return True
    except OSError:
        return False


def stop_leftovers(exe: Path) -> int:
    """Hängengebliebene Spiele aus UNSEREM Ordner beenden, Anzahl zurückgeben.

    Wird das Programm geschlossen, während das Spiel läuft, bleibt etl.exe übrig. Es hält etconsole.log fest
    (WinError 32 bei jeder weiteren Map) und belegt den Port
    (das neue Spiel weicht dann aus, wir fragen das alte: "Map lädt nicht"). Verglichen wird der volle Pfad – ein ET:Legacy,
    das der Nutzer selbst spielt, liegt woanders und bleibt unberührt."""
    if not IS_WIN:
        stopped = 0
        for link in Path("/proc").glob("[0-9]*/exe"):
            try:
                if os.path.samefile(link, exe):
                    os.kill(int(link.parent.name), 9)
                    stopped += 1
            except OSError:         # fremder oder gerade beendeter Prozess
                pass
        return stopped
    import ctypes
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):      # PROCESSENTRY32W
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                    ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
                    ("szExeFile", w.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = w.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    k.TerminateProcess.argtypes = [w.HANDLE, w.UINT]
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)     # TH32CS_SNAPPROCESS
    if not snap or snap == w.HANDLE(-1).value:
        return 0
    pids, e = [], Entry()
    e.dwSize = ctypes.sizeof(Entry)
    more = k.Process32FirstW(snap, ctypes.byref(e))
    while more:
        if e.szExeFile.lower() == exe.name.lower():
            pids.append(e.th32ProcessID)
        more = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    stopped = 0
    for pid in pids:
        h = k.OpenProcess(0x1000 | 0x0001 | 0x00100000, False, pid)     # Pfad abfragen, beenden, warten
        if not h:
            continue
        buf, size = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
        try:
            if (k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
                    and os.path.samefile(buf.value, exe) and k.TerminateProcess(h, 1)):
                k.WaitForSingleObject(h, 10000)     # erst danach sind die Dateien wirklich frei
                stopped += 1
        except OSError:
            pass
        finally:
            k.CloseHandle(h)
    return stopped


def _die_with_us(proc: subprocess.Popen) -> None:
    """Windows: Das Spiel (samt seinem ffmpeg) endet mit diesem Programm, auch wenn nur das Fenster geschlossen wird.
    Ein „Job“ mit KILL_ON_JOB_CLOSE erledigt das: Windows schließt unser Handle beim Ende, egal wie es kommt."""
    if not IS_WIN:
        return
    import ctypes
    from ctypes import wintypes as w
    global _job
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    if _job is None:
        class Limits(ctypes.Structure):     # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            _fields_ = [("times", ctypes.c_int64 * 2), ("LimitFlags", w.DWORD), ("ws", ctypes.c_size_t * 2),
                        ("ActiveProcessLimit", w.DWORD), ("Affinity", ctypes.c_size_t), ("prio", w.DWORD * 2),
                        ("io", ctypes.c_uint64 * 6), ("mem", ctypes.c_size_t * 4)]
        lim = Limits()
        lim.LimitFlags = 0x2000             # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        job = k.CreateJobObjectW(None, None)
        if not job or not k.SetInformationJobObject(job, 9, ctypes.byref(lim), ctypes.sizeof(lim)):
            return
        _job = job                          # nie schließen: das Schließen beendet das Spiel
    k.AssignProcessToJobObject(_job, int(proc._handle))


_job = None


class GameError(RuntimeError):
    pass


class Game:
    def __init__(self, game_dir: Path, home_dir: Path, width: int = 1920, height: int = 1080, fps: int = 60,
                 port: int = 27961, xvfb: bool = False, ffmpeg_dir: Path | None = None, log=print):
        self.dir = game_dir
        self.home = home_dir
        self.width, self.height, self.fps = width, height, fps
        self.port = port
        self.pw = "mv" + str(os.getpid())
        self.xvfb = xvfb
        self.ffmpeg_dir = ffmpeg_dir
        self.log = log
        self.mod = self.home / "legacy"
        self.mod.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ Prozess
    @property
    def exe(self) -> Path:
        if IS_WIN:
            return self.dir / "etl.exe"
        return self.dir / ("etl." + platform.machine())

    # ET liest nur 32 Einträge von der Kommandozeile ein – alles darüber hinaus (z. B. +devmap)
    # würde still verworfen. Deshalb steht dort nur, was beim Start feststehen muss; der Rest kommt
    # per Konfigurationsdatei, und jede Aufrufstelle übergibt ihre eigenen Werte ebenfalls als Datei.
    MAX_CMDLINE = 32

    def _cfg(self, name: str, cvars: dict[str, str], commands: list[str] = ()) -> str:
        lines = [f'set {k} "{v}"' for k, v in cvars.items()] + list(commands)
        (self.mod / name).write_text("\n".join(lines) + "\n", encoding="latin-1")
        return name

    def _cmd(self, extra: list[str], sound: bool) -> list[str]:
        base_cfg = self._cfg("mv_base.cfg", {
            "r_picmip": "0", "r_texturebits": "32", "r_ext_texture_filter_anisotropic": "1",
            "r_ext_max_anisotropy": "16", "cl_allowDownload": "0", "cl_autoupdate": "0", "ui_autoredirect": "0",
        })
        base = [
            "+set", "fs_homepath", str(self.home),
            "+set", "com_recommendedSet", "1", "+set", "com_introplayed", "1", "+set", "logfile", "2",
            "+set", "cl_profile", "mapvideo", "+set", "net_port", str(self.port),
            "+set", "r_mode", "-1", "+set", "r_customwidth", str(self.width), "+set", "r_customheight", str(self.height),
            "+set", "r_fullscreen", "0", "+set", "r_noborder", "1", "+set", "r_swapInterval", "0",
            "+set", "r_ext_multisample", "4" if not self.xvfb else "0", "+set", "s_initsound", "1" if sound else "0",
            "+exec", base_cfg,
        ]
        entries = sum(1 for a in base + extra if a.startswith("+"))
        if entries > self.MAX_CMDLINE:
            raise GameError(f"Interner Fehler: {entries} Startbefehle (ET erlaubt {self.MAX_CMDLINE})")
        cmd = [str(self.exe)] + base + extra
        if self.xvfb:
            cmd = ["xvfb-run", "-a", "-s", f"-screen 0 {self.width}x{self.height}x24"] + cmd
        return cmd

    def _start(self, extra: list[str], sound: bool, logname: str) -> subprocess.Popen:
        # Nach einem Absturz fragt ET:Legacy beim Start nach dem abgesicherten Modus – das blockiert
        for pid in (self.home / "legacy" / "profiles").glob("*/profile.pid"):
            pid.unlink(missing_ok=True)
        env = os.environ.copy()
        if self.ffmpeg_dir:
            env["PATH"] = str(self.ffmpeg_dir) + os.pathsep + env.get("PATH", "")
        if not sound:
            env["SDL_AUDIODRIVER"] = "dummy"
        self._drop_console()
        logf = open(self.home / logname, "w", encoding="utf-8", errors="replace")
        flags = subprocess.CREATE_NO_WINDOW if IS_WIN and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        proc = subprocess.Popen(self._cmd(extra, sound), cwd=self.dir, stdout=logf, stderr=subprocess.STDOUT,
                                env=env, creationflags=flags, start_new_session=not IS_WIN)
        _die_with_us(proc)
        return proc

    def _drop_console(self) -> None:
        """Protokoll des vorigen Laufs löschen – sonst läse _reason() dessen Fehler. Windows gibt Dateien nach dem
        Ende eines Programms (oder während der Virenprüfung) manchmal erst verzögert frei: kurz warten, ein
        hängendes altes Spiel beenden, und erst dann mit einer verständlichen Meldung aufgeben."""
        for n in range(20):
            try:
                (self.mod / "etconsole.log").unlink(missing_ok=True)
                return
            except PermissionError:
                stop_leftovers(self.exe)
                time.sleep(0.5)
        raise GameError("Ein altes ET:Legacy läuft noch und lässt sich nicht beenden – bitte im Task-Manager etl.exe "
                        "beenden oder den PC neu starten")

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        """Prozess samt Kindern beenden (xvfb-run startet Xvfb und das Spiel als Kinder)."""
        if IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            try:
                os.killpg(proc.pid, 15)
            except (ProcessLookupError, PermissionError):
                proc.kill()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()

    # -------------------------------------------------------------- Netz
    def _udp(self, msg: str, wait: float = 1.0) -> str | None:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(wait)
        try:
            s.sendto(b"\xff\xff\xff\xff" + msg.encode("latin-1"), ("127.0.0.1", self.port))
            return s.recv(65535)[4:].decode("latin-1", "replace")
        except (socket.timeout, ConnectionResetError, OSError):
            return None
        finally:
            s.close()

    def rcon(self, cmd: str) -> str | None:
        return self._udp(f"rcon {self.pw} {cmd}")

    def _console(self) -> str:
        """Was das Spiel geschrieben hat, ohne Farben. etl.exe ist unter Windows ein Fensterprogramm und schreibt
        nichts nach außen (record.log blieb leer) – darum zusätzlich sein eigenes Protokoll (logfile 2)."""
        import re
        try:
            text = (self.mod / "etconsole.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return re.sub(r"\x1b\[[0-9;]*m|\^[^^\s]", "", text)

    def _keep_log(self, logname: str) -> None:
        """Leeres record.log/render.log mit dem Protokoll des Spiels füllen."""
        f = self.home / logname
        try:
            if not f.exists() or not f.stat().st_size:
                f.write_text(self._console(), encoding="utf-8")
        except OSError:
            pass

    def _reason(self) -> str:
        """Warum der Server die Map abgebrochen hat, z. B. ein Fehler im Map-Script.
        Nur diese eine Meldung zählt: "ERROR: …" schreibt das Spiel auch bei Kleinigkeiten (fehlender Ton, Tippfehler
        in der objdata), und die Map läuft trotzdem (nkcomplex_b3, quickie)."""
        import re
        text = self._console()
        m = re.search(r"Server (?:fatal )?crashed: ([^\n]+)", text)
        if m:
            return ": " + m.group(1).strip(" -")[:250]
        # Map-Datei fehlt: Das Spiel bleibt dann ohne Fehler im Hauptmenü stehen
        m = re.search(r"Can't find map ([^\n]+)", text)
        return ": " + m.group(0).strip()[:250] if m else ""

    def _wait_up(self, proc: subprocess.Popen, timeout: float = 240) -> None:
        t = time.time()
        while time.time() - t < timeout:
            if proc.poll() is not None:
                raise GameError(f"ET:Legacy wurde beim Laden der Map beendet{self._reason()} (Log: record.log)")
            r = self._udp("getstatus", 0.5)
            if r and "mapname" in r:
                return
            if self._reason():
                # Der Server ist gescheitert, das Fenster aber noch offen (Hauptmenü) – nicht bis zum Ende warten
                raise GameError(f"ET:Legacy kann die Map nicht laden{self._reason()} (Log: record.log)")
            time.sleep(1)
        raise GameError("Map lädt nicht (Zeitüberschreitung)")

    @staticmethod
    def _wait_ffmpeg_done(video: Path, timeout: float = 600) -> None:
        """ffmpeg läuft als Kindprozess von ET:Legacy und schreibt nach dessen Ende noch weiter –
        warten, bis sein Log das Ende meldet (oder die Datei sich nicht mehr ändert)."""
        log = Path(str(video) + "-log.txt")
        t0, last, still = time.time(), -1, 0
        while time.time() - t0 < timeout:
            try:
                tail = log.read_text(encoding="utf-8", errors="replace")[-3000:]
            except OSError:
                tail = ""
            if "muxing overhead" in tail or "Conversion failed" in tail:
                time.sleep(0.5)
                return
            size = video.stat().st_size if video.exists() else -1
            still = still + 1 if size == last else 0
            last = size
            if (still >= 10 and not log.exists()) or still >= 30:   # Datei ändert sich nicht mehr
                return
            time.sleep(1)

    def renderer(self) -> str | None:
        """Grafikchip laut Spiel-Log (GL_RENDERER), z. B. "Intel(R) UHD Graphics 630" oder "llvmpipe"."""
        import re
        try:
            text = (self.home / "record.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        m = re.search(r"GL_RENDERER:\s*(.+)", re.sub(r"\x1b\[[0-9;]*m", "", text))
        return m.group(1).strip() if m else None

    # ----------------------------------------------------------- Aufnahme
    def record(self, mapname: str, seconds: float, bots: int, timescale: float = 1.0,
               follow_every: float = 15.0, demo: str = "mapvideo") -> Path:
        """Startet die Map lokal, holt Bots dazu und nimmt eine Demo auf (Zuschauer folgt Bots)."""
        rec_cfg = self._cfg("mv_record.cfg", {
            "sv_pure": "0", "rconpassword": self.pw, "sv_maxclients": "24",
            "omnibot_enable": "1" if bots else "0", "g_doWarmup": "0", "g_warmup": "0",
            "timelimit": "60", "g_gametype": "2", "com_maxfps": "125",
            "sv_hostname": "mapvideo", "g_teamForceBalance": "0", "cg_draw2D": "1",
        }, [f"devmap {mapname}"])
        extra = ["+exec", rec_cfg]
        proc = self._start(extra, sound=False, logname="record.log")
        try:
            self._wait_up(proc)
            time.sleep(3)
            if bots:
                self.rcon(f"bot maxbots {bots}")
                self.rcon("bot balanceteams 1")
                time.sleep(8)  # Bots treten bei
            if timescale != 1:
                self.rcon(f"timescale {timescale}")
            demo_file = self.mod / "demos" / f"{demo}.dm_84"
            if demo_file.exists():
                demo_file.unlink()
            # Erst aufnehmen, wenn der Spieler wirklich in der Map ist: "record" so lange wiederholen,
            # bis die Demo-Datei entsteht (beim ersten Start lädt ET:Legacy Shader/Texturen länger).
            t_rec = time.time()
            while True:
                self.rcon(f"record {demo}")
                time.sleep(3)
                if demo_file.exists():
                    break
                if proc.poll() is not None:
                    raise GameError("ET:Legacy wurde vor der Aufnahme beendet (Log: record.log)")
                if time.time() - t_rec > 180:
                    raise GameError("Aufnahme startet nicht – Spieler kommt nicht in die Map (Log: record.log)")
            if bots:
                self.rcon("follownext")
            start = time.time()
            last_follow = start
            real = seconds / timescale
            while time.time() - start < real:
                if proc.poll() is not None:
                    raise GameError("ET:Legacy wurde während der Aufnahme beendet")
                if bots and time.time() - last_follow >= follow_every / timescale:
                    self.rcon("follownext")
                    last_follow = time.time()
                time.sleep(0.5)
            self.rcon("stoprecord")
            time.sleep(1)
        finally:
            if proc.poll() is None:
                self.rcon("quit")
                try:
                    proc.wait(15)
                except subprocess.TimeoutExpired:
                    self._kill(proc)
            self._keep_log("record.log")
        if not demo_file.exists() or demo_file.stat().st_size < 10000:
            raise GameError("Keine Demo aufgenommen (Log: record.log)")
        return demo_file

    # ------------------------------------------------------------ Render
    def render(self, demo: str, cam_frames: list[tuple[float, ...]], after_frames: int, out_name: str,
               sound: bool, vcodec: str = "-c:v libx264 -preset ultrafast -crf 12 -pix_fmt yuv420p",
               timeout: float = 14400) -> Path:
        """Demo abspielen: erst Kamerafahrten (freecam), danach after_frames Bilder normale Ansicht."""
        scripts = self._write_camera_scripts(cam_frames, after_frames)
        # kein "-movflags faststart": das Zwischenvideo wird nur geschnitten, und das
        # nachträgliche Umkopieren (bei 2 GB etliche Sekunden) lief noch, wenn das Spiel schon beendet war
        pipe = f"{vcodec} -r {self.fps} -codec:a aac -b:a 192k"
        (self.mod / "mv_render.cfg").write_text("\n".join([
            # ET:Legacy bremst sich sonst selbst: minimiert 10 Bilder/s, ohne Fokus com_maxfps/2.
            # Beim Rendern ist jedes Spielbild ein Videobild – also so schnell wie möglich laufen lassen.
            "set com_maxfps 500", "set com_maxfpsUnfocused 500", "set com_maxfpsMinimized 500",
            "set cg_draw2D 0", "set cg_drawSpectatorNames 0", "set cg_drawGun 1", "set cg_fov 90", "set cg_drawCrosshair 0",
            "set con_notifytime 0", "set cg_teamChatTime 0", "set cg_drawFPS 0",
            f"set cl_aviFrameRate {self.fps}", f'set cl_aviPipeFormat "{pipe}"',
            f"video-pipe {out_name}",
            "freecam" if cam_frames else "",
            f"exec {scripts[0]}",
        ]) + "\n", encoding="latin-1")
        video = self.mod / "videos" / f"{out_name}.mp4"
        if video.exists():
            video.unlink()
        extra = ["+set", "com_maxfps", "0", "+set", "cg_draw2D", "0", "+demo", demo, "+wait", "30", "+exec", "mv_render.cfg"]
        proc = self._start(extra, sound=sound, logname="render.log")
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self._kill(proc)
            raise GameError("Rendern dauerte zu lange")
        finally:
            self._keep_log("render.log")
        self._wait_ffmpeg_done(video)
        if not video.exists() or video.stat().st_size < 100000:
            raise GameError("Kein Video entstanden (Log: render.log, videos/*-log.txt)")
        return video

    def _write_camera_scripts(self, frames: list[tuple[float, ...]], after_frames: int) -> list[str]:
        """freecamsetpos je Bild, in Stücken (Befehlspuffer des Spiels ist 128 KB groß).

        Die Engine arbeitet den Befehlspuffer zweimal pro Bild ab (vor Server- und vor
        Client-Frame) und "wait" zählt je Durchlauf eins herunter: "wait 2" = genau ein Bild.
        """
        chunk = 900
        names = []
        parts = [frames[i:i + chunk] for i in range(0, len(frames), chunk)] or [[]]
        for i in range(len(parts)):
            names.append(f"mv_cam{i:03d}.cfg")
        for i, part in enumerate(parts):
            lines = [f"freecamsetpos {x:.1f} {y:.1f} {z:.1f} {p:.2f} {yw:.2f} 0;wait 2" for x, y, z, p, yw in part]
            if i + 1 < len(parts):
                lines.append(f"exec {names[i + 1]}")
            else:
                if frames:
                    lines.append("freecam")  # zurück zur aufgenommenen Ansicht (Bots folgen)
                lines.append("set cg_draw2D 0")
                left = after_frames
                while left > 0:
                    lines.append(f"wait {min(left, 1000) * 2}")
                    left -= 1000
                lines += ["stopvideo", "wait 10", "quit"]
            (self.mod / names[i]).write_text("\n".join(lines) + "\n", encoding="latin-1")
        return names
