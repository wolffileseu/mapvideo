"""Auswahl des Formats der Endfassung (H.265 mit Grafikkarte, sonst H.264) – ohne Grafikkarte, ffmpeg wird nachgeahmt."""
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from mapvideo import encoder, i18n


class FinalFormatTest(unittest.TestCase):
    def setUp(self):
        encoder._cache.clear()
        encoder._broken.clear()
        self.log = []

    def pick(self, enc, code=0, wanted="auto", **kw):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], code, b"", b"")) as r:
            out = encoder.finals(Path("ffmpeg"), enc, 18, wanted, log=self.log.append, **kw)
        return [n for n, _ in out], out, r

    def test_h265_when_the_card_can(self):
        for enc, hevc in (("h264_nvenc", "hevc_nvenc"), ("h264_qsv", "hevc_qsv"), ("h264_amf", "hevc_amf")):
            names, out, _ = self.pick(enc)
            self.assertEqual(names, [hevc, enc, "libx264"])
            self.assertIn("hvc1", out[0][1])
            self.assertNotIn("{", " ".join(o for _, o in out))
            self.assertIn("21", out[0][1].split())      # 18 + 3: sonst wird H.265 nicht kleiner

    def test_h264_when_it_cannot(self):
        self.assertEqual(self.pick("h264_amf", code=1)[0], ["h264_amf", "libx264"])
        self.assertTrue(any("H.264" in l for l in self.log))

    def test_setting_and_cpu(self):
        names, _, run = self.pick("h264_nvenc", wanted="h264")
        self.assertEqual((names, run.called), (["h264_nvenc", "libx264"], False))
        names, _, run = self.pick("libx264")
        self.assertEqual((names, run.called), (["libx264"], False))

    def test_tested_once_and_in_the_size_of_the_video(self):
        _, _, r = self.pick("h264_nvenc", width=3840, height=2160)
        self.assertTrue(any("3840x2160" in a for a in r.call_args[0][0]))
        self.assertFalse(self.pick("h264_nvenc", width=3840, height=2160)[2].called)

    def test_broken_one_is_left_out(self):
        self.pick("h264_amf")
        encoder.mark_broken(Path("ffmpeg"), "hevc_amf")
        self.assertEqual(self.pick("h264_amf")[0], ["h264_amf", "libx264"])

    def test_english(self):
        i18n.set_lang("en")
        try:
            self.assertEqual(i18n.tr("   Format: H.265 (kleinere Datei, schnellerer Upload)"), "   Format: H.265 (smaller file, faster upload)")
            self.assertEqual(i18n.tr("   hevc_amf hat beim Schnitt versagt: x – neuer Versuch mit h264_amf"),
                             "   hevc_amf failed while editing: x – retrying with h264_amf")
        finally:
            i18n.set_lang("de")


if __name__ == "__main__":
    unittest.main()
