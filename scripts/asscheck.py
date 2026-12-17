"""Read standard ASS without normalizing away manual edits. Never rewrite an input."""
import difflib
import hashlib
import json
import math
import re
import wave
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from evidence import dump, ff, load


FORMAT = "layer start end style name marginl marginr marginv effect text".split()
TAGS = re.compile(r"\{[^{}]*\}")


def stamp(value):
    m = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d)\.(\d\d)", value.strip())
    if not m:
        raise ValueError(f"非法 ASS 时间 {value!r}")
    h, m, s, cs = map(int, m.groups())
    return ((h * 60 + m) * 60 + s) * 100 + cs


@dataclass
class Event:
    line: int
    kind: str
    fields: list

    @property
    def start(self):
        return stamp(self.fields[1])

    @property
    def end(self):
        return stamp(self.fields[2])

    @property
    def style(self):
        return self.fields[3].strip()

    @property
    def effect(self):
        return self.fields[8].strip()

    @property
    def text(self):
        return self.fields[9]

    @property
    def body(self):
        return TAGS.sub("", self.text)

    @property
    def visible(self):
        return self.body.replace(r"\N", "\n").replace(r"\n", "\n").replace(r"\h", " ")

    def protected(self):
        if self.kind == "Comment":
            return {"comments": tuple(self.fields)}
        # A reset shifted across words can change the second speaker even if its value is identical.
        tags = []
        offset = 0
        for tag in TAGS.finditer(self.text):
            tags.append((tag.start() - offset, tag[0]))
            offset += len(tag[0])
        return dict(structure=(self.fields[0], *self.fields[4:9]),
                    timing=tuple(self.fields[1:3]), style=self.fields[3],
                    text=self.body, inline=tuple(tags))


class Document:
    def __init__(self, path):
        self.raw = path.read_bytes()
        self.sha = hashlib.sha256(self.raw).hexdigest()
        self.headers = defaultdict(list)
        self.events = []
        self.styles = set()
        self.duplicates = set()
        section = ""
        for n, line in enumerate(self.raw.decode("utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            if line.strip().startswith("[") and line.strip().endswith("]"):
                section = line.strip().lower()
            kind, sep, rest = line.partition(":")
            if section == "[events]" and kind.strip().lower() in ("dialogue", "comment"):
                fields = rest.lstrip().split(",", 9)
                if not sep or len(fields) != 10:
                    raise ValueError(f"第 {n} 行 ASS 事件字段不完整")
                e = Event(n, kind.strip().title(), fields)
                try:
                    stamp(fields[1])
                    stamp(fields[2])
                except ValueError as err:
                    raise ValueError(f"第 {n} 行 {err}") from err
                self.events.append(e)
                continue
            if section == "[events]" and kind.strip().lower() == "format":
                if [s.strip().lower() for s in rest.split(",")] != FORMAT:
                    raise ValueError(f"第 {n} 行不是标准 ASS 事件字段顺序")
            if section == "[v4+ styles]" and kind.strip().lower() == "style":
                name = rest.split(",", 1)[0].strip()
                if name in self.styles:
                    self.duplicates.add(name)
                self.styles.add(name)
            group = "project" if section == "[aegisub project garbage]" else "template"
            self.headers[group].append(line)
        if not self.styles or not any(e.kind == "Dialogue" for e in self.events):
            raise ValueError("需要含 V4+ Styles 和 Dialogue 的 UTF-8 ASS，请检查格式和内容")


def guard(a):
    manual, new = Document(a.manual), Document(a.candidate)
    with (a.out / "snapshot.ass").open("xb") as f:
        f.write(manual.raw)
    allowed = set(a.allow)
    changes, blocked = [], set()

    def record(fields, old, cur):
        forbidden = sorted(set(fields) - allowed)
        blocked.update(forbidden)
        changes.append(dict(fields=sorted(fields), blocked=forbidden, before=old, after=cur))

    for key in ("template", "project"):
        if manual.headers[key] != new.headers[key]:
            record([key], None, None)

    # Match unchanged full events first. Never guess which line survives a split or a merge.
    def key(e):
        return e.kind, tuple(e.fields)

    def describe(e):
        return dict(line=e.line, kind=e.kind, effect=e.effect, fields=e.fields)

    old, cur = manual.events, new.events
    matcher = difflib.SequenceMatcher(None, list(map(key, old)), list(map(key, cur)), autojunk=False)
    for op, i, j, k, m in matcher.get_opcodes():
        if op == "equal":
            continue
        left, right = old[i:j], cur[k:m]
        if len(left) != len(right) or any(x.kind != y.kind for x, y in zip(left, right)):
            record(["structure"], list(map(describe, left)), list(map(describe, right)))
            continue
        for x, y in zip(left, right):
            before, after = x.protected(), y.protected()
            fields = [f for f in before if before[f] != after[f]]
            if fields:
                record(fields, describe(x), describe(y))
    for e in cur:
        if e.end <= e.start:
            record(["invalid_time"], None, describe(e))
    dump(a.out / "guard.json", dict(manual_sha256=manual.sha, candidate_sha256=new.sha,
         allowed=sorted(allowed), blocked=sorted(blocked), changes=changes, passed=not blocked))
    print(f"核对 {len(old)} → {len(cur)} 条事件，{len(changes)} 处变化或异常。报告 {a.out / 'guard.json'}")
    if blocked:
        raise SystemExit("受保护范围有变化或时轴无效，请复核 " + ", ".join(sorted(blocked)))


def compare_srt(path, rows, flag):
    import pysubs2
    sub = pysubs2.load(str(path), format_="srt", encoding="utf-8-sig")
    if len(rows) != len(sub):
        return [f"SRT {len(sub)} 条，ASS 对白 {len(rows)} 条，停止逐行比对"]
    for e, item in zip(rows, sub):
        if (e.start*10, e.end*10) != (item.start, item.end):
            flag(e, "SRT 时轴不一致")
        if e.visible.strip() != item.plaintext.strip():
            flag(e, "SRT 正文不一致")
    return []


def check_lines(doc, rows, flag):
    from draft import norm
    for e in doc.events:
        if e.end <= e.start:
            flag(e, "结束时间未晚于开始时间", True)
        if e.style not in doc.styles:
            flag(e, "未定义样式 " + e.style, True)
        if e.kind == "Comment":
            continue
        if not e.visible.strip():
            flag(e, "空白字幕", True)
        if "{" in e.body or "}" in e.body:
            flag(e, "检查未配对的 ASS 标签", True)
        for tag in TAGS.findall(e.text):
            for name in re.findall(r"\\r([^\\}]*)", tag):
                if name and name not in doc.styles:
                    flag(e, "未定义句内样式 " + name, True)
        if re.search(r"待核|待译|待确认|待复核|TODO|�", e.visible, re.I):
            flag(e, "检查是否有待核标记混入正文")
    for e in rows:
        if len(norm(e.visible))*100 > 4*(e.end-e.start):
            flag(e, "超过每秒 4 字，请检查可读性")
        if re.search("[ぁ-ゖァ-ヺ]", e.visible):
            flag(e, "检查日文是否需要保留")
        if e.visible.lstrip().startswith("- "):
            if e.visible.count("- ") < 2:
                flag(e, "检查单人条前导短横线")
            elif not re.search(r"\{[^{}]*\\(?:r[^\\}]+|3c&)", e.text):
                flag(e, "检查多人接话的句内分色")
    # Only compare consecutive dialogue within a layer. Track the furthest end for nested overlap.
    layers = defaultdict(list)
    for e in rows:
        layers[e.fields[0].strip()].append(e)
    for group in layers.values():
        prev = None
        for e in sorted(group, key=lambda x: (x.start, x.line)):
            if prev and e.start < prev.end:
                flag(e, f"与第 {prev.line} 行重叠，核实是否同时发言")
                flag(prev, f"与第 {e.line} 行重叠，核实是否同时发言")
            elif prev and 0 < e.start-prev.end < 20:
                flag(prev, f"距下一条仅 {(e.start-prev.end)/100:.2f} 秒")
            if not prev or e.end > prev.end:
                prev = e


def clips(folder, source, items, context):
    """Share audio between nearby issues. File names never depend on subtitle text."""
    groups = []
    for i, item in enumerate(items):
        if item["end"] <= item["start"]:
            continue
        lo, hi = max(0, item["start"]-context), item["end"]+context
        if groups and lo <= groups[-1][1] and hi - groups[-1][0] <= 60:
            groups[-1][1] = max(groups[-1][1], hi)
            groups[-1][2].append(i)
        else:
            groups.append([lo, hi, [i]])
    if groups:
        (folder / "audio").mkdir()
    for n, (lo, hi, indices) in enumerate(groups, 1):
        name = f"audio/{n:04}.wav"
        ff("-ss", lo, "-i", source.resolve(), "-t", hi-lo, "-map", "0:a:0",
           "-ac", 1, "-ar", 16000, "-c:a", "pcm_s16le", folder / name)
        with wave.open(str(folder / name), "rb") as f:
            duration = f.getnframes() / f.getframerate()
        for i in indices:
            if items[i]["end"] > lo + duration + .05:
                raise ValueError(f"音轨未覆盖第 {items[i]['line']} 行，请检查原片版本和时轴")
            items[i].update(audio=name, offset=round(lo, 3))
    return len(groups)


def audit(a):
    if not 0 <= a.context < math.inf:
        raise ValueError("回听余量须为非负秒数")
    doc = Document(a.ass)
    dialogues = [e for e in doc.events if e.kind == "Dialogue"]
    rows = [e for e in dialogues if e.style not in a.note_style]
    errors = [f"样式重名 {s}" for s in sorted(doc.duplicates)]
    issues = {}
    comments = defaultdict(list)
    for e in doc.events:
        if e.kind == "Comment" and e.effect:
            comments[e.effect].append(e)
            linked = re.search(r"(?:^|\|)for:(D\d+)(?:\||$)", e.effect)
            if linked:
                comments[linked[1]].append(e)

    def flag(e, msg, fatal=False):
        if fatal:
            errors.append(f"第 {e.line} 行 {msg}")
        item = issues.setdefault(e.line, dict(line=e.line, id=e.effect, kind=e.kind, style=e.style,
                                 start=e.start/100, end=e.end/100, text=e.visible, flags=[]))
        if msg not in item["flags"]:
            item["flags"].append(msg)

    check_lines(doc, rows, flag)
    if a.srt:
        errors.extend(compare_srt(a.srt, rows, flag))
    if a.review:
        review = load(a.review)
        if not review or any(x.get("ass_sha256") != doc.sha for x in review):
            raise ValueError("待核清单缺少同版 ASS 指纹或指纹不符，请移除 --review 并重新检查当前稿")
        by_id = {e.effect: e for e in rows}
        if len(by_id) != len(rows):
            raise ValueError("字幕编号不唯一，无法附加旧清单")
        for x in review:
            e = by_id.get(x["display_id"])
            if e is None or x["display_cs"] != [e.start, e.end]:
                raise ValueError("旧清单与当前字幕无法一一对应")
            for msg in x["flags"]:
                flag(e, f"{x['id']} · {msg}")
    transcript = load(a.ja) if a.ja else []
    for e in rows:
        if e.line not in issues:
            continue
        item = issues[e.line]
        item["resets"] = [s for tag in TAGS.findall(e.text) for s in re.findall(r"\\r([^\\}]+)", tag)]
        matches = []
        for k in e.effect.split("+"):
            key = k.split("|")[0] if re.match(r"^D\d+\|", k) else k
            options = [c for c in comments.get(key, []) if e.start <= c.start < c.end <= e.end]
            if len(options) == 1:
                matches.extend(options)
        if matches:
            item["ja"] = " / ".join(c.visible for c in matches)
        if transcript:
            item["overlap"] = [dict(start=x["start"], end=x["end"], ja=x["ja"])
                               for x in transcript if x["start"] < e.end/100 and x["end"] > e.start/100]
    items = sorted(issues.values(), key=lambda x: (x["start"], x["line"]))
    count = clips(a.out, a.audio, items, a.context) if a.audio else 0
    report = dict(ass_sha256=doc.sha, context=a.context, dialogue=len(rows),
                  notes=len(dialogues)-len(rows), comments=len(doc.events)-len(dialogues),
                  styles=dict(Counter(e.style for e in rows)), errors=errors,
                  audio_clips=count, issues=items)
    dump(a.out / "audit.json", report)
    template = Path(__file__).resolve().parents[1] / "assets" / "review.html"
    data = json.dumps(report, ensure_ascii=False).replace("<", r"\u003c")
    (a.out / "index.html").write_text(template.read_text(encoding="utf-8").replace("/*REPORT*/", data),
                                      encoding="utf-8")
    print(f"对白 {len(rows)} 条，待核 {len(items)} 条，结构错误 {len(errors)} 处。打开 {a.out / 'index.html'}")
    if errors:
        raise SystemExit("请核对 audit.json 中的 errors")
