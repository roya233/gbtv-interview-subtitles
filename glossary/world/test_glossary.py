"""Offline data, relationship and extraction checks. Run with: python -m unittest -v"""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import extract


class Glossary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=extract.load(extract.HERE/"gbf_world.json")
        cls.entries={r["ja"]:r for r in cls.doc["entries"]}
        cls.index=extract.compile_index()
        cls.hints=extract.load(extract.HERE/"world_hints.json")

    def match(self,s,ep=""):
        return extract.extract([(1,0,s)],ep,self.index)

    def test_unique_and_counts(self):
        entries=self.entries
        stats=self.doc["meta"]["stats"]
        self.assertEqual(len(entries),len(self.doc["entries"]))
        self.assertEqual(len(entries),stats["headwords"])
        self.assertEqual(sum(r["new_headword"] for r in entries.values()),stats["new_headwords"])
        self.assertEqual(len({extract.normalize(k) for k in entries}),len(entries))
        self.assertEqual(self.hints,{j:x["zh"] for j,x in entries.items() if x["mode"]=="提示"})
        merged=extract.load(extract.HERE/"gbtv_merged.json")
        diff=extract.load(extract.HERE/"new_hints.json")
        self.assertEqual(len(merged)-len(diff),stats["original_hints"])
        self.assertEqual(diff,{k:v for k,v in self.hints.items() if not entries[k]["old_hint"]})
        for j,v in self.hints.items():
            self.assertEqual(merged[j],v)
        for r in entries.values():
            self.assertTrue(r["ja"] and r["zh"] and r["topics"])
            self.assertTrue(set(r["sources"])<=set(self.doc["sources"]))
            self.assertNotIn("�",r["zh"])
            if r["basis"]=="编辑建议":
                self.assertEqual(r["mode"],"语境")

    def test_individual_matches(self):
        for j,r in self.entries.items():
            out=self.match(j)
            self.assertIn(j,out["counts"],j)
            self.assertEqual(j in out["hints"],r["mode"]=="提示",j)
            for alt in r["aliases"]:
                if extract.normalize(alt)!=extract.normalize(j):
                    self.assertNotIn(j,self.match(alt)["hints"])

    def test_priority(self):
        text="十賢者、アーカルム、アーカルムの転世、レプリカルド・サンドボックス、六竜、十二神将、古戦場、空の民"
        vals=self.match(text)["hints"]
        self.assertEqual(list(vals.values()),"十贤者 阿卡姆 阿卡姆的转世 转世沙盒 六龙 十二神将 古战场 空之民".split())
        self.assertEqual(self.match("アーカルムの十賢者")["hints"],{"アーカルムの十賢者":"阿卡姆十贤者"})
        self.assertNotIn("古戦場",self.match("決戦！星の古戦場")["counts"])

    def test_safety_and_variants(self):
        for text in ["スタンプ","デスティニー","システム","パーシヴァル","マリア・テレサ"]:
            self.assertFalse(set(self.match(text)["counts"]) & {"シヴァ","デス","シス","スタン"})
        self.assertFalse(self.match("砂、石、グラフェス、六龍、アーカルムの転生、10賢者")["hints"])
        self.assertEqual(self.match("グラフェス")["matches"][0]["kind"],"语境待核")
        self.assertEqual(self.match("アーカルムの転生")["matches"][0]["kind"],"别名待核")

    def test_episode_overrides(self):
        jp="シェロカルテとサラーサとロベリア"
        self.assertEqual(list(self.match(jp)["hints"].values()),["榭洛科特","萨拉萨","洛贝利亚"])
        self.assertEqual(list(self.match(jp,"394")["hints"].values()),["谢落科特","莎拉萨","洛贝利亚"])
        self.assertEqual(self.match(jp,"393")["hints"]["サラーサ"],"萨拉萨")

    def test_groups(self):
        pairs=self.doc["relationships"]
        self.assertEqual(Counter(x["group"] for x in pairs),{"十贤者":10,"十天众":10,"十二神将":12,"六龙":6})
        self.assertEqual(len({x["actor"] for x in pairs}),38)
        self.assertEqual(len({x["related"] for x in pairs if x["related"]}),20)
        for j,k in [("ニーア","デス"),("ロベリア","ザ・タワー"),("ウーノ","一伐槍"),("エッセル","十狼雷")]:
            self.assertEqual(self.entries[j]["related"],[k])
            self.assertEqual(self.entries[k]["related"],[j])

    def test_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name,s,t in [("a.srt","1\n00:00:15,500 --> 00:00:18,000\n六竜\n","00:00:15,500"),
                ("a.lrc","[00:03.00]六竜","00:03.00"),
                ("a.json",json.dumps([{"id":"X1","start":0,"ja":"六竜"}]),0)]:
                f=Path(tmp)/name
                f.write_text(s,encoding="utf-8-sig")
                out=extract.extract(extract.lines(f),index=self.index)
                self.assertEqual(out["matches"][0]["start"],t)
                self.assertEqual(out["hints"],{"六竜":"六龙"})


if __name__=="__main__":
    unittest.main()
