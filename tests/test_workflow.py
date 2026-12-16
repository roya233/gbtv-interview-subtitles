import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pysubs2

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from draft import proposals
from evidence import dump


def cue(i, start, end, ja="はい", zh="好的"):
    return dict(id=f"U{i}", start=start, end=end, ja=ja, zh=zh, speaker="嘉宾")


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-X", "utf8", SCRIPTS/"gbtv.py", *args],
                                cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr.decode("utf-8", "replace"))

    def make_evidence(self, words, vad):
        dump(self.root/"range.json", {"start": 0, "end": 8})
        dump(self.root/"cues.json", [{"words": [dict(start=s, end=e, word=w)
                                                 for s, e, w in words]}])
        dump(self.root/"vad.json", [dict(start=s, end=e) for s, e in vad])

    def test_import_roundtrip_and_no_overwrite(self):
        (self.root/"a.lrc").write_text("[00:02.40]はい\n[00:03.00]\n", encoding="utf-8")
        (self.root/"b.srt").write_text("1\n00:00:02,400 --> 00:00:03,000\n好的\n", encoding="utf-8")
        self.run_cli("pairs", "a.lrc", "b.srt", "-o", "对照")
        self.run_cli("draft", "对照/cues.json", "-o", "初稿")
        ass = self.root/"初稿/draft.ass"
        original = ass.read_bytes()
        events = pysubs2.load(str(ass), encoding="utf-8-sig")
        self.assertEqual([(e.type, e.text) for e in events], [("Comment", "はい"), ("Dialogue", "好的")])
        srt = pysubs2.load(str(ass.with_suffix(".srt")), encoding="utf-8-sig")
        self.assertEqual([(e.start, e.end, e.text) for e in srt], [(2400, 3000, "好的")])
        self.run_cli("draft", "对照/cues.json", "-o", "初稿", ok=False)
        self.assertEqual(original, ass.read_bytes())

    def test_missing_translation_and_template(self):
        dump(self.root/"edit.json", [cue(1, 1, 2, zh="")])
        template = pysubs2.SSAFile()
        template.append(pysubs2.SSAEvent(text="不得迁移"))
        template.styles["嘉宾"] = pysubs2.SSAStyle(fontsize=45)
        template.save(str(self.root/"ref.ass"))
        self.run_cli("draft", "edit.json", "--template", "ref.ass", "-o", "new")
        result = pysubs2.load(str(self.root/"new/needs-translation.ass"), encoding="utf-8-sig")
        self.assertEqual(result.styles["嘉宾"].fontsize, 45)
        self.assertEqual([e.text for e in result], ["はい", "はい"])
        self.assertFalse((self.root/"new/draft.ass").exists())

    def test_mismatch(self):
        (self.root/"a.lrc").write_text("[00:02.40]はい", encoding="utf-8")
        (self.root/"b.srt").write_text("1\n00:00:02,431 --> 00:00:03,100\n好的\n", encoding="utf-8")
        self.run_cli("pairs", "a.lrc", "b.srt", "-o", "bad", ok=False)
        self.assertFalse((self.root/"bad/cues.json").exists())

    def test_timing(self):
        self.make_evidence([(1.10, 2.02, "はい。")], [(1.08, 2.08)])
        rows = [cue(1, 1, 2), cue(2, 2.31, 3.5, "次です")]
        data = proposals(rows, self.root, False)
        self.assertEqual(data[0]["suggested_cs"], [108, 231])
        self.assertEqual(data[0]["output_cs"], [100, 200])
        self.assertEqual(proposals(rows, self.root, True)[0]["output_cs"], [108, 231])

    def test_ambiguous_and_overlap(self):
        self.make_evidence([(1.1, 1.5, "はい"), (1.6, 2, "はい")], [(1.1, 2)])
        self.assertEqual(proposals([cue(1, 1, 2)], self.root, True)[0]["output_cs"], [100, 200])
        rows = [cue(1, 1, 2), cue(2, 1.8, 3)]
        self.assertEqual([r["output_cs"] for r in proposals(rows, self.root, True)],
                         [[100, 200], [180, 300]])
        self.assertNotIn("短正间隔", proposals([cue(1, 1, 2), cue(2, 2.20, 3)], None, False)[0]["flags"])
        self.assertIn("短正间隔", proposals([cue(1, 1, 2), cue(2, 2.19, 3)], None, False)[0]["flags"])

    def test_invalid_input(self):
        for rows in [[cue(1, 3, 3)], [cue(1, 1, 2), cue(1, 3, 4)], [cue(2, 5, 6), cue(1, 2, 3)]]:
            with self.assertRaises(ValueError):
                proposals(rows, None, False)
