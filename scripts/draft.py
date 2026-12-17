"""Generate a fresh, reviewable subtitle draft. Never patch existing ASS events."""
import copy
import hashlib
import math
import re
import unicodedata

import pysubs2 as sub

from evidence import dump, load


def norm(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum())


def cs(seconds):
    return int(math.floor(seconds * 100 + .50000001))


def proposals(rows, asr_dir, apply):
    """Use centiseconds for both ASS and SRT. Ambiguous matches stay untouched."""
    report = []
    words, speech = [], []
    lo, hi = 0, 0
    if asr_dir:
        info = load(asr_dir / "range.json")
        lo, hi = cs(info["start"]), cs(info["end"])
        words = [(cs(w["start"]), cs(w["end"]), norm(w["word"]))
                 for s in load(asr_dir / "cues.json") for w in s["words"]
                 if norm(w["word"])]
        speech = [(cs(x["start"]), cs(x["end"])) for x in load(asr_dir / "vad.json")]
    used = set()
    latest_end = 0
    for i, r in enumerate(rows):
        a, b = cs(r["start"]), cs(r["end"])
        if not isinstance(r["id"], str) or not re.fullmatch(r"[\w.-]+", r["id"]):
            raise ValueError(f"第 {i+1} 条编号请只使用文字、数字、点、下划线或短横线")
        if r["id"] in used or a < 0 or b <= a or r["start"] < 0:
            raise ValueError(f"编号重复、为空或时轴无效，检查第 {i+1} 条")
        used.add(r["id"])
        flags = []
        before = latest_end
        latest_end = max(latest_end, b)
        after = cs(rows[i+1]["start"]) if i+1 < len(rows) else math.inf
        if i and a < cs(rows[i-1]["start"]):
            raise ValueError("请按入点排序")
        overlap = a < before or b > after
        if overlap:
            flags.append("时间重叠，核实是否为同时发言")
        if 0 < after-b < 20:
            flags.append("短正间隔")
        start, end = a, b
        target = norm(r["ja"])
        if asr_dir and (a < lo or b > hi):
            flags.append("本次识别未覆盖")
        elif asr_dir and not overlap:
            local = [(x, y, t) for x, y, t in words if a-50 <= x and y <= b+50]
            # Only match complete words. Several identical interjections can occur in one window.
            hits = []
            for j, (x, _, _) in enumerate(local):
                text = ""
                for _, y, token in local[j:]:
                    text += token
                    if not target.startswith(text):
                        break
                    if text == target:
                        hits.append((x, y))
                        break
            if len(hits) != 1 or len(target) < 2:
                flags.append("日文无法唯一对齐或过短")
            else:
                x, y = hits[0]
                heads = [s for s, e in speech if abs(s-x) <= 20 and e > x]
                tails = [e for s, e in speech if abs(e-y) <= 30 and s < y]
                if len(heads) == 1 and abs(x-a) <= 30 and before <= min(x, heads[0]) < b:
                    start = min(x, heads[0])
                else:
                    flags.append("核对首音")
                if len(tails) == 1 and abs(y-b) <= 30 and max(y, tails[0]) <= after:
                    # Cover the full tail and leave up to 300 ms on non-contiguous speech.
                    end = max(b, min(max(y, tails[0])+30, after, hi))
                    if 0 < after-end < 20 and after <= hi:
                        end = after
                else:
                    flags.append("核对句尾或拖音")
        if start >= end:
            raise ValueError(f"{r['id']} 校时后时长无效")
        result = [start, end] if apply else [a, b]
        if not r["zh"].strip():
            flags.append("缺中文初译")
        if not r.get("speaker", "").strip():
            flags.append("说话人待核")
        if len(norm(r["zh"])) * 100 > 4 * (result[1]-result[0]):
            flags.append("超过每秒 4 字，请检查可读性")
        report.append(dict(id=r["id"], original_cs=[a, b], suggested_cs=[start, end],
                           output_cs=result, flags=flags))
    for prev, cur in zip(report, report[1:]):
        if prev["suggested_cs"][1] > cur["suggested_cs"][0] and prev["original_cs"][1] <= cur["original_cs"][0]:
            # Two independent moves into a gap can collide. Retain the later original onset.
            cur["suggested_cs"][0] = cur["original_cs"][0]
            cur["output_cs"][0] = cur["original_cs"][0]
            cur["flags"].append("相邻建议冲突，保留原入点")
    return report


def plain(text):
    # Cue input is plain text. Do not execute ASS override codes from transcripts.
    text = "\n".join(text.strip().splitlines())
    return text.translate(str.maketrans({"\\": "＼", "{": "｛", "}": "｝"})).replace("\n", r"\N")


def display_groups(rows, report, joins):
    """Only group explicit adjacent pairs. Preserve both source ids and both speech times."""
    positions = {r["id"]: i for i, r in enumerate(rows)}
    if not isinstance(joins, list):
        raise ValueError("配对表应为编号对的列表")
    used, first = set(), set()
    for pair in joins:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(n, str) for n in pair):
            raise ValueError("每组只填两个编号")
        left, right = pair
        i = positions.get(left)
        if i is None or positions.get(right) != i + 1 or used.intersection(pair):
            raise ValueError(f"{pair} 必须为未配对的相邻回合，按原顺序填写")
        if (rows[i]["end"] > rows[i+1]["start"] or
                report[i]["output_cs"][1] > report[i+1]["output_cs"][0]):
            raise ValueError(f"{pair} 有重叠，请保留独立字幕")
        if any(not r.get("speaker", "").strip() or not r["zh"].strip() or
               len(r["zh"].strip().splitlines()) != 1 for r in rows[i:i+2]):
            raise ValueError(f"{pair} 先确认两人的姓名及单行翻译")
        first.add(i)
        used.update(pair)
    i = 0
    while i < len(rows):
        stop = i + (2 if i in first else 1)
        yield rows[i:stop], report[i:stop]
        i = stop


def build(a):
    rows = load(a.cues)
    if not rows:
        raise ValueError("字幕列表为空")
    report = proposals(rows, a.asr, a.calibrate)
    ass, srt = sub.SSAFile(), sub.SSAFile()
    ass.info.update(PlayResX="1920", PlayResY="1080", Title="GBTV 待复核稿")
    ass.styles["Default"] = sub.SSAStyle(fontname=a.font, fontsize=70, outline=4,
        shadow=0, marginl=9, marginr=9, marginv=0, alignment=sub.Alignment.BOTTOM_CENTER)
    if a.template:
        src = sub.load(str(a.template), encoding="utf-8-sig")
        for key in ("PlayResX", "PlayResY", "WrapStyle", "ScaledBorderAndShadow"):
            if key in src.info:
                ass.info[key] = src.info[key]
        ass.styles.update(src.styles)
    colors = [(25, 93, 160), (157, 49, 83), (12, 112, 87), (112, 65, 158), (147, 77, 16)]
    index = 0
    def speaker(r, event):
        nonlocal index
        name = r.get("speaker", "").strip() or "Default"
        if re.search(r"[,{}\r\n\\]", name):
            raise ValueError(f"{r['id']} 人物名包含 ASS 特殊符号")
        if name not in ass.styles:
            style = copy.deepcopy(ass.styles["Default"])
            style.outlinecolor = sub.Color(*colors[index % len(colors)])
            ass.styles[name] = style
            index += 1
            event["flags"].append("使用临时人物样式")
        return name

    joins = load(a.join) if a.join else []
    for group, events in display_groups(rows, report, joins):
        names = [speaker(r, event) for r, event in zip(group, events)]
        display_id = "+".join(r["id"] for r in group)
        start, end = events[0]["output_cs"][0], events[-1]["output_cs"][1]
        texts = []
        for r, event in zip(group, events):
            event.update(display_id=display_id, display_cs=[start, end])
            if not (r["zh"].strip() or r["ja"].strip()):
                raise ValueError(f"{r['id']} 日文和中文均为空")
            texts.append(plain(r["zh"] if r["zh"].strip() else r["ja"]))
            if r["ja"].strip():
                x, y = event["output_cs"]
                ass.append(sub.SSAEvent(start=x*10, end=y*10, type="Comment",
                                        effect=r["id"], text=plain(r["ja"])))
        text = " ".join(texts)
        if len(group) == 2:
            if names[0] != names[1]:
                text = "- " + texts[0] + r" {\r" + names[1] + "}- " + texts[1]
            events[0]["flags"].append("检查配对后是否提前露字或遮挡画面")
        line = sub.SSAEvent(start=start*10, end=end*10, style=names[0], effect=display_id, text=text)
        ass.append(line)
        srt.append(sub.SSAEvent(start=line.start, end=line.end, text=re.sub(r"\{[^}]*\}", "", text)))
    stem = "draft" if all(r["zh"].strip() for r in rows) else "needs-translation"
    path = a.out / (stem+".ass")
    ass.save(str(path), encoding="utf-8-sig")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    for item in report:
        item["ass_sha256"] = digest
    srt.save(str(a.out / (stem+".srt")), encoding="utf-8-sig")
    dump(a.out / "review.json", report)
    print(stem, len(report), "个回合，", len(srt), "条字幕。仅为初稿，仍需对照原片进行一部分人工校对，并微调时轴。")
