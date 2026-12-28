"""Reparatur von Map-Scripts mit einer Klammer zu viel."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from mapvideo import scriptfix
from mapvideo.game import Game
from mapvideo.main import fix_script

GOOD = """game_manager
{
	spawn
	{
		wm_axis_respawntime 30 // }
	}
}
radio
{
	death
	{
		wm_announce "}"
		trigger game_manager steal_tank
	}
}
"""
ORPHAN = """
	trigger steal_tank
	{
		accum 4 set 1
	}
}
tank
{
	spawn
	{
	}
}
"""


class ScriptFixTest(unittest.TestCase):
    def test_good_script_is_left_alone(self):
        self.assertIsNone(scriptfix.repair(GOOD))
        self.assertIsNone(scriptfix.repair(""))

    def test_events_go_back_to_their_owner(self):
        out = scriptfix.repair(GOOD + ORPHAN)
        blocks, start = scriptfix._blocks(out)
        self.assertIsNone(start)
        self.assertEqual(sorted(blocks), ["game_manager", "radio", "tank"])
        self.assertLess(out.index("trigger steal_tank"), out.index("radio\n"))
        self.assertEqual(out.count("{"), out.count("}") - 2)      # zwei "}" stehen im Kommentar und im Text
        self.assertIsNone(scriptfix.repair(out))

    def test_unknown_owner_and_single_bracket(self):
        out = scriptfix.repair(GOOD + ORPHAN.replace("steal_tank", "nobody_calls_me"))
        self.assertIn("mapvideo_ohne_block", scriptfix._blocks(out)[0])
        self.assertIsNone(scriptfix.repair(out))
        self.assertIsNone(scriptfix._blocks(scriptfix.repair(GOOD + "}\n"))[1])

    def test_file_is_written_beside_the_pk3(self):
        with tempfile.TemporaryDirectory() as d:
            pk3 = Path(d) / "a.pk3"
            for text, want in ((GOOD, False), (GOOD + ORPHAN, True)):
                with zipfile.ZipFile(pk3, "w") as z:
                    z.writestr("maps/My_Map.script", text)
                self.assertEqual(fix_script(pk3, "my_map", Path(d), lambda _: None), want)
                self.assertEqual((Path(d) / "etmain/maps/my_map.script").exists(), want)


class GameLogTest(unittest.TestCase):
    def test_reason_from_the_games_own_log(self):
        with tempfile.TemporaryDirectory() as d:
            g = Game(Path(d), Path(d) / "home")
            self.assertEqual(g._reason(), "")
            # harmlose Meldungen sind kein Abbruch (nkcomplex_b3 lief in 1.5.1 deswegen nicht)
            (g.mod / "etconsole.log").write_text("  0 ^1ERROR: file maps/a.objdata, line 9: newline inside string\n", encoding="utf-8")
            self.assertEqual(g._reason(), "")
            (g.mod / "etconsole.log").write_text("  0 ----- Server Shutdown (Server crashed: G_Script_ScriptParse(), Error (line 252): x\n", encoding="utf-8")
            self.assertEqual(g._reason(), ": G_Script_ScriptParse(), Error (line 252): x")
            (g.home / "record.log").write_text("")
            g._keep_log("record.log")
            self.assertIn("line 252", (g.home / "record.log").read_text())


if __name__ == "__main__":
    unittest.main()
