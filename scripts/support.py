"""Optional read-only diagnostics and episode-scoped review suggestions."""
import importlib.metadata
import math
import re
import subprocess
import sys

from evidence import dump, load
from models import FILES, verified


def doctor(a):
    report = dict(python=sys.version.split()[0], packages={}, models={}, filters={})
    for name in ("pysubs2", "imageio-ffmpeg", "numpy", "faster-whisper", "onnxruntime",
                 "rapidocr", "sherpa-onnx", "yt-dlp"):
        try:
            report["packages"][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            report["packages"][name] = None
    for name in FILES:
        try:
            verified(a.models, name)
            state = "校验通过"
        except FileNotFoundError:
            state = "未找到"
        except ValueError:
            state = "校验失败"
        report["models"][name] = state
    try:
        import imageio_ffmpeg
        result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-filters"],
                                capture_output=True, check=True, timeout=15)
        for name in ("ass", "fps", "setpts"):
            report["filters"][name] = bool(re.search(r"(?m)^\s*\S+\s+" + name + r"\s",
                                                      result.stdout.decode("utf-8", "replace")))
    except (ImportError, RuntimeError, OSError, subprocess.SubprocessError) as err:
        report["ffmpeg_error"] = type(err).__name__
    dump(a.out / "environment.json", report)
    print("Python", report["python"])
    for group in ("packages", "models", "filters"):
        for name, value in report[group].items():
            print(name, value if value is not None else "未安装")
    if "ffmpeg_error" in report:
        print("FFmpeg 检查失败", report["ffmpeg_error"])
    print("只检测本机版本、滤镜和可选模型文件，未执行识别或测试显卡。")


def suggestions(a):
    rules = load(a.rules)
    if str(rules["episode"]) != a.episode:
        raise ValueError("请核对规则文件和当前期号")
    rows = load(a.cues)
    by_id = {r["id"]: i for i, r in enumerate(rows)}
    if len(by_id) != len(rows) or any(r["end"] <= r["start"] or r["start"] < 0 or
            (i and rows[i-1]["start"] > r["start"]) for i, r in enumerate(rows)):
        raise ValueError("请核对编号、入点顺序和时长")
    result = []
    for q in rules.get("aliases", []):
        if not (0 <= q["start"] < q["end"] < math.inf and q["heard"] and q["candidate"]):
            raise ValueError("误听候选需要时间窗、原词和候选词")
        for r in rows:
            if q["start"] <= r["start"] and r["end"] <= q["end"] and q["heard"] in r["ja"]:
                result.append(dict(id=r["id"], kind="误听候选", original=r["ja"],
                                   heard=q["heard"], candidate=q["candidate"], reason=q.get("reason", ""),
                                   start=r["start"], end=r["end"]))
    for q in rules.get("boundaries", []):
        i = by_id[q["id"]]
        r = rows[i]
        side, t = q["side"], q["time"]
        if (side not in ("start", "end") or not 0 <= t < math.inf
                or q["kind"] not in ("cut", "caption")):
            raise ValueError("检查边界类型、入点或出点及时间")
        onset, tail = q["speech"]
        if not 0 <= onset < tail < math.inf:
            raise ValueError("请填写已核对的实际首音和音尾")
        start, end = (t, r["end"]) if side == "start" else (r["start"], t)
        reasons = []
        if abs(t-r[side]) > .300000001:
            reasons.append("相距超过 0.30 秒")
        if start > onset or end < tail:
            reasons.append("未覆盖完整发音")
        if onset-start > .300000001:
            reasons.append("可能提前露字")
        if any(prev["end"] > start for prev in rows[:i]) or (
                i+1 < len(rows) and end > rows[i+1]["start"]):
            reasons.append("与其他回合重叠")
        if q["kind"] == "caption" and q.get("same_content") is not True:
            reasons.append("未确认原生字幕内容对应")
        result.append(dict(id=q["id"], kind=q["kind"], side=side, original=r[side],
                           time=t, speech=q["speech"], blocked=reasons))
    dump(a.out / "suggestions.json", dict(episode=a.episode, suggestions=result))
    print(f"列出 {len(result)} 项，含不宜采用的边界。请逐处回听，未改动原稿。")
