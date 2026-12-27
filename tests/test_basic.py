import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from mapvideo.bsp import parse_entities, vec
from mapvideo.camera import look_angles
from mapvideo.game import Game
from mapvideo.pk3 import read_map
from mapvideo.video import _p


class Basic(unittest.TestCase):
    def test_entities(self):
        ents = parse_entities('{\n"classname" "worldspawn"\n}\n{\n"classname" "info_limbo_camera"\n"origin" "1 2 3"\n}')
        self.assertEqual(ents[1]["classname"], "info_limbo_camera")
        self.assertEqual(vec(ents[1]["origin"]), (1.0, 2.0, 3.0))

    def test_look_angles(self):
        pitch, yaw = look_angles((0, 0, 100), (100, 0, 0))
        self.assertAlmostEqual(pitch, 45.0)
        self.assertAlmostEqual(yaw, 0.0)

    def test_pk3_arena(self):
        with tempfile.TemporaryDirectory() as d:
            pk3 = Path(d) / "x.pk3"
            with zipfile.ZipFile(pk3, "w") as z:
                z.writestr("maps/mymap.bsp", b"IBSP")
                z.writestr("scripts/mymap.arena", '{\nmap "mymap"\nlongname "^1My ^7Map"\nauthor "Someone"\n}')
                z.writestr("levelshots/mymap.jpg", b"jpg")
            m = read_map(pk3)[0]
            self.assertEqual((m.mapname, m.title, m.author), ("mymap", "My Map", "Someone"))
            self.assertEqual(m.levelshot_ext, "jpg")

    def test_camera_script_one_frame_per_line(self):
        with tempfile.TemporaryDirectory() as d:
            g = Game(Path(d), Path(d) / "home")
            names = g._write_camera_scripts([(1, 2, 3, 4, 5)] * 1000, after_frames=1500)
            self.assertEqual(len(names), 2)
            first = (Path(d) / "home" / "legacy" / names[0]).read_text().splitlines()
            self.assertTrue(first[0].endswith(";wait 2"))
            last = (Path(d) / "home" / "legacy" / names[1]).read_text()
            self.assertIn("wait 2000", last)
            self.assertIn("wait 1000", last)
            self.assertTrue(last.strip().endswith("quit"))

    def test_ffmpeg_path(self):
        self.assertEqual(_p(Path("C:/a b/x.ttf")), "'C\\:/a b/x.ttf'")


if __name__ == "__main__":
    unittest.main()


class CmdlineLimitTest(unittest.TestCase):
    def test_under_32_entries(self):
        import tempfile
        from mapvideo.game import Game
        with tempfile.TemporaryDirectory() as d:
            g = Game(Path(d), Path(d) / "home", 1920, 1080, 60, xvfb=True)
            for extra in (["+exec", "mv_record.cfg"],
                          ["+set", "com_maxfps", "0", "+set", "cg_draw2D", "0", "+demo", "x", "+wait", "30", "+exec", "r.cfg"]):
                cmd = g._cmd(extra, False)
                self.assertLessEqual(sum(1 for a in cmd if a.startswith("+")), 32)


class ThumbnailTextTest(unittest.TestCase):
    def test_split_title(self):
        from mapvideo.thumbnail import split_title
        self.assertEqual(split_title("Supply Depot"), ("SUPPLY", "DEPOT"))
        self.assertEqual(split_title("Thud in the Grass B2"), ("THUD IN THE", "GRASS B2"))
        self.assertEqual(split_title("Oasis"), ("", "OASIS"))

    def test_meta_roundtrip(self):
        from mapvideo.main import read_meta, write_meta
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.txt"
            write_meta(p, "T", ["a", "b"], "Line 1\n\nLine 2", ["SUPPLY", "DEPOT", "by X"])
            p.write_text(p.read_text(encoding="utf-8").replace("by X", "by Y"), encoding="utf-8")
            t, tags, desc, th = read_meta(p, "", [], "", ["", "", ""])
            self.assertEqual((t, tags, desc, th), ("T", ["a", "b"], "Line 1\n\nLine 2", ["SUPPLY", "DEPOT", "by Y"]))

    def test_psd_template_renders(self):
        from PIL import Image
        from mapvideo.thumbnail import PsdTemplate, ASSETS
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "t.jpg"
            PsdTemplate(ASSETS / "thumbnail_vorlage.psd").render(Image.new("RGB", (1920, 1080), (40, 60, 90)),
                                                                 "SUPPLY", "DEPOT", "by X", "Enemy Territory Map", out)
            self.assertEqual(Image.open(out).size, (1280, 720))


class LanguageTest(unittest.TestCase):
    def test_english_output_and_config(self):
        import tomllib
        from mapvideo import i18n
        from mapvideo.main import default_config, DEFAULT_CONFIG
        i18n.set_lang("en")
        try:
            self.assertEqual(i18n.tr("   Gerendert in 123 s"), "   Rendered in 123 s")
            self.assertEqual(i18n.tr("   Aufnahme läuft (4.0 Min.) …"), "   Recording (4.0 min) …")
            self.assertEqual(i18n.tr("   Video-Encoder: Prozessor (x264)"), "   Video encoder: CPU (x264)")
            self.assertEqual(i18n.tr("FEHLER bei a.zip: Keine Demo aufgenommen (Log: record.log)"),
                             "ERROR with a.zip: No demo recorded (log: record.log)")
        finally:
            i18n.set_lang("de")
        self.assertEqual(i18n.tr("   Gerendert in 1 s"), "   Gerendert in 1 s")
        en = tomllib.loads(default_config("en"))
        de = tomllib.loads(DEFAULT_CONFIG)
        self.assertEqual(en["allgemein"]["sprache"], "en")
        self.assertEqual({k: sorted(v) for k, v in en.items()}, {k: sorted(v) for k, v in de.items()})
        self.assertNotIn("Kamerafahrten", default_config("en"))


class LanguageMusicLineTest(unittest.TestCase):
    def test_length_line(self):
        from mapvideo import i18n
        i18n.set_lang("en")
        try:
            self.assertEqual(i18n.tr("   Länge nach Musik: 4.1 Min. → Überflug 91 s + Gameplay 151 s"),
                             "   Length from music: 4.1 min → flyover 91 s + gameplay 151 s")
            self.assertEqual(i18n.tr("   Musik: a.mp3"), "   Music: a.mp3")
        finally:
            i18n.set_lang("de")
