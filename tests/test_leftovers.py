"""Übrig gebliebene Spiele (Windows) und das gesperrte Protokoll – aus dem Fehlerbericht zu 1.5.2."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from mapvideo import game

ARGS = ["-n", "60", "127.0.0.1"] if game.IS_WIN else ["60"]      # läuft eine Minute


class LockedConsoleTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.g = game.Game(self.dir / "g", self.dir / "h", log=lambda m: None)

    def test_waits_until_the_file_is_free(self):
        with mock.patch.object(Path, "unlink", side_effect=[PermissionError, PermissionError, None]) as u, \
                mock.patch.object(game.time, "sleep"), mock.patch.object(game, "stop_leftovers") as s:
            self.g._drop_console()
        self.assertEqual((u.call_count, s.call_count), (3, 2))

    def test_clear_message_when_it_stays_locked(self):
        with mock.patch.object(Path, "unlink", side_effect=PermissionError), \
                mock.patch.object(game.time, "sleep"), mock.patch.object(game, "stop_leftovers"):
            with self.assertRaisesRegex(game.GameError, "etl.exe"):
                self.g._drop_console()

    def test_missing_map_is_a_reason(self):
        (self.g.mod / "etconsole.log").write_text("Can't find map maps/x.bsp\n", encoding="utf-8")
        self.assertIn("maps/x.bsp", self.g._reason())


class LeftoverTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def fake(self, folder: str) -> Path:
        (self.dir / folder).mkdir()
        src = os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE") if game.IS_WIN else shutil.which("sleep")
        return Path(shutil.copy(src, self.dir / folder / "etl.exe"))

    def test_only_our_own_game_is_stopped(self):
        ours, foreign = self.fake("ours"), self.fake("foreign")
        a, b = (subprocess.Popen([str(p), *ARGS], stdout=subprocess.DEVNULL) for p in (ours, foreign))
        try:
            self.assertEqual(game.stop_leftovers(ours), 1)
            self.assertIsNotNone(a.wait(5))
            self.assertIsNone(b.poll())
            self.assertEqual(game.stop_leftovers(ours), 0)
        finally:
            b.kill()
            b.wait()

    @unittest.skipUnless(game.IS_WIN, "Job-Objekte gibt es nur unter Windows")
    def test_game_ends_with_us(self):
        exe = self.fake("job")
        # poll() vorher: sonst bewiese "nichts übrig" auch ein Spiel, das nie gestartet ist
        code = ("import subprocess, os, time; from mapvideo import game; "
                f"p = subprocess.Popen({[str(exe), *ARGS]!r}, stdout=subprocess.DEVNULL); "
                "game._die_with_us(p); time.sleep(1); os._exit(0 if p.poll() is None else 3)")
        subprocess.run([sys.executable, "-c", code], check=True, cwd=Path(__file__).parent.parent)
        time.sleep(1)
        self.assertEqual(game.stop_leftovers(exe), 0)       # nichts übrig


if __name__ == "__main__":
    unittest.main()
