import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pysubs2

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "scripts/gbtv.py"
EX = ROOT / "examples"
TEMPLATE = ROOT / "assets/gbtv.ass"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, *args, out="test", ok=True):
        target = self.root / out
        result = subprocess.run([sys.executable, "-X", "utf8", APP, *args, "-o", target],
                                cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr.decode("utf-8", "replace"))
        return target

    def write(self, name, data):
        f = self.root / name
        f.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return f

    def demo(self):
        return self.cli("draft", EX/"cues.json", "--template", TEMPLATE,
                        "--join", EX/"joins.json", out="demo")

    def test_template_and_pair(self):
        template = pysubs2.load(str(TEMPLATE))
        self.assertFalse(template.events)
        self.assertNotIn("File:", TEMPLATE.read_text(encoding="utf-8-sig"))
        folder = self.demo()
        events = pysubs2.load(str(folder/"draft.ass"), encoding="utf-8-sig")
        d = [e for e in events if not e.is_comment]
        self.assertEqual(len(d), 3)
        self.assertEqual(len(events), 7)
        self.assertEqual((d[1].effect, d[1].start, d[1].end), ("U0002+U0003", 2800, 5100))
        self.assertEqual(d[1].text, r"- 是尼娅。 {\r小野友树}- 哦！")
        self.assertNotIn(r"\r", (folder/"draft.srt").read_text(encoding="utf-8-sig"))
        report = load(folder/"review.json")
        self.assertEqual(report[1]["output_cs"], [280, 430])
        self.assertEqual(report[2]["display_cs"], [280, 510])

    def test_joins_do_not_guess(self):
        rows = load(EX/"cues.json")
        rows[2]["speaker"] = rows[1]["speaker"]
        target = self.cli("draft", self.write("edit.json", rows), "--join", EX/"joins.json")
        self.assertIn("是尼娅。 哦！", (target/"draft.ass").read_text(encoding="utf-8-sig"))
        pairs = [["U0001", "U0002"], ["U0002", "U0003"]]
        self.cli("draft", EX/"cues.json", "--join", self.write("bad.json", pairs), out="dup", ok=False)
        rows[2]["start"] = 4.21
        self.cli("draft", self.write("overlap.json", rows), "--join", EX/"joins.json", out="bad", ok=False)

    def test_guard_snapshot_and_inline_scope(self):
        manual = self.demo()/"draft.ass"
        original = manual.read_bytes()
        text = original.decode("utf-8-sig")
        edit = text.replace(r"{\r小野友树}", r"{\r旁白}").replace("今天的主题", "今天的话题")
        f = self.write("edit.ass", edit)
        target = self.cli("guard", manual, f, "--allow", "text", ok=False)
        self.assertEqual(load(target/"guard.json")["blocked"], ["inline"])
        self.assertEqual((target/"snapshot.ass").read_bytes(), original)
        self.assertEqual(manual.read_bytes(), original)
        self.cli("guard", manual, f, "--allow", "text", "inline", out="allowed")
        change = self.write("comment.ass", text.replace("おお！", "えっ！"))
        t = self.cli("guard", manual, change, "--allow", "timing", "style", out="denied", ok=False)
        self.assertEqual(load(t/"guard.json")["blocked"], ["comments"])

    def test_guard_timing_and_structure(self):
        manual = self.demo()/"draft.ass"
        lines = manual.read_text(encoding="utf-8-sig").splitlines()
        lines[-1] = lines[-1].replace("0:00:08.50", "0:00:08.60")
        f = self.write("timing.ass", "\n".join(lines))
        self.cli("guard", manual, f, "--allow", "timing")
        t = self.cli("guard", manual, self.write("drop.ass", "\n".join(lines[:-1])),
                     "--allow", "text", "timing", out="dropped", ok=False)
        self.assertIn("structure", load(t/"guard.json")["blocked"])

    def test_audit_review_version_and_pair(self):
        folder = self.demo()
        f = folder/"draft.ass"
        args = ["--review", folder/"review.json", "--srt", folder/"draft.srt", "--ja", EX/"cues.json"]
        target = self.cli("audit", f, *args)
        report = load(target/"audit.json")
        self.assertFalse(report["errors"])
        self.assertEqual(report["ass_sha256"], hashlib.sha256(f.read_bytes()).hexdigest())
        item, = report["issues"]
        self.assertEqual(item["resets"], ["小野友树"])
        self.assertEqual(item["ja"], "ニーアです。 / おお！")
        self.assertEqual(len(item["overlap"]), 2)
        with f.open("ab") as stream:
            stream.write(b"\n")
        self.cli("audit", f, *args, out="changed", ok=False)

    def test_audit_notes_gaps_and_unsafe_text(self):
        text = TEMPLATE.read_text(encoding="utf-8-sig").rstrip() + "\n"
        text += "Dialogue: 0,0:00:00.00,0:00:01.00,旁白,,0,0,0,,甲\n"
        text += "Dialogue: 0,0:00:00.00,0:00:02.00,注释,,0,0,0,,题卡\n"
        text += "Dialogue: 0,0:00:01.20,0:00:02.20,旁白,,0,0,0,,乙\n"
        text += "Dialogue: 0,0:00:02.39,0:00:03.00,旁白,,0,0,0,,{\\r未定义}</script><script>bad()</script>"
        target = self.cli("audit", self.write("a.ass", text), ok=False)
        report = load(target/"audit.json")
        self.assertEqual(report["notes"], 1)
        self.assertEqual(len(report["issues"]), 2)
        self.assertIn("0.19", report["issues"][0]["flags"][0])
        self.assertIn("未定义句内样式", report["errors"][0])
        self.assertNotIn("<script>bad()", (target/"index.html").read_text(encoding="utf-8"))

    def test_glossary_and_episode_isolation(self):
        source = self.write("jp.txt", "シェロカルテ、ロベリア、アウギュステ列島、スタンプ")
        for mode, args in (("default", ()), ("base", ("--glossary", "base"))):
            with self.subTest(mode=mode):
                usual = load(self.cli("terms", source, *args, out=mode)/"terms.json")
                ep = load(self.cli("terms", source, *args, "--episode", "394", out=mode+"394")/"terms.json")
                self.assertEqual(usual["シェロカルテ"], "榭洛科特")
                self.assertEqual(ep["シェロカルテ"], "谢落科特")
                self.assertEqual(ep["ロベリア"], "洛贝利亚")
                self.assertEqual(ep["アウギュステ列島"], "奥古斯提列岛")
                self.assertNotIn("アウギュステ", ep)
                self.assertNotIn("スタン", ep)
        root = ROOT/"glossary"
        all_terms = load(root/"成品/gbf_terms_expanded.json")
        for row in load(root/"seed.json"):
            self.assertEqual(all_terms[row["japanese"]], row["chinese"])

    def test_world_and_merged_glossaries(self):
        source = self.write("show.lrc", "[00:02.40]小野友樹、六竜、シェロカルテ、グラフェス、アーカルムの転生")
        base = self.cli("terms", source, "--glossary", "base", out="base")
        world = self.cli("terms", source, "--glossary", "world", out="world")
        both = self.cli("terms", source, "--glossary", "merged", "--episode", "394", out="both")
        self.assertNotIn("六竜", load(base/"terms.json"))
        self.assertFalse((base/"term_review.json").exists())
        self.assertEqual(load(world/"terms.json"), {"六竜":"六龙", "シェロカルテ":"榭洛科特"})
        self.assertEqual(load(both/"terms.json"),
                         {"小野友樹":"小野友树", "六竜":"六龙", "シェロカルテ":"谢落科特"})
        report = load(both/"term_review.json")
        self.assertEqual(report["counts"], load(both/"counts.json"))
        self.assertEqual(report["hints"], load(both/"terms.json"))
        self.assertEqual(report["matches"][-1]["start"], "00:02.40")
        self.assertEqual([x["kind"] for x in report["matches"][-2:]], ["语境待核","别名待核"])

    def test_terms_default_is_merged(self):
        source = self.write("show.txt", "小野友樹、十賢者、アーカルム、六竜、グラフェス")
        default = self.cli("terms", source)
        merged = self.cli("terms", source, "--glossary", "merged", out="merged")
        for name in ("terms.json", "counts.json", "term_review.json"):
            self.assertEqual(load(default/name), load(merged/name))
        self.assertEqual(load(default/"terms.json"),
                         {"小野友樹":"小野友树", "十賢者":"十贤者", "アーカルム":"阿卡姆", "六竜":"六龙"})
        last = load(default/"term_review.json")["matches"][-1]
        self.assertEqual((last["word"], last["kind"]), ("グラフェス", "语境待核"))

    def test_review_only_suggestions(self):
        args = ["suggest", EX/"asr.json", EX/"rules.json", "--episode"]
        self.cli(*args, "other", out="other", ok=False)
        suggestions = load(self.cli(*args, "demo")/"suggestions.json")["suggestions"]
        self.assertEqual(suggestions[0]["id"], "U0002")
        self.assertFalse(suggestions[1]["blocked"])
        self.assertIn("未覆盖完整发音", suggestions[2]["blocked"])
