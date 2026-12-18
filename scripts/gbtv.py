"""GBTV subtitle workbench. All outputs go to a new directory."""
import argparse
import sys
from pathlib import Path

import evidence


def draft(a):
    from draft import build
    build(a)


def terms(a):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if a.glossary == "base":
        from glossary.extract import matches, read_source
        hints, counts = matches(read_source(a.source), a.episode)
    else:
        from glossary.world.extract import compile_index, extract, lines
        index = compile_index(merged=a.glossary == "merged")
        report = extract(lines(a.source), a.episode or "", index)
        hints, counts = report["hints"], report["counts"]
        evidence.dump(a.out / "term_review.json", report)
        print("请在 term_review.json 中核对别名、异译与原句。")
    evidence.dump(a.out / "terms.json", hints)
    evidence.dump(a.out / "counts.json", counts)
    print(f"命中 {len(counts)} 个词形，导出 {len(hints)} 条初译提示。未改动原稿。")


def main():
    from asscheck import audit, guard
    from support import doctor, suggestions
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, fn, desc, *paths):
        p = commands.add_parser(name, help=desc, description=desc)
        p.set_defaults(run=fn)
        for path in paths:
            p.add_argument(path, type=Path)
        p.add_argument("-o", "--out", type=Path, required=True, help="新的输出目录")
        return p

    command("prepare", evidence.prepare, "从原片提取 16 kHz 单声道 WAV", "video")
    p = command("clip", evidence.excerpt, "截取试听 WAV，加 --ass 生成带字幕的预览 MP4", "video")
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--ass", type=Path)
    command("pairs", evidence.pairs, "配对 ChickenRice 日文 LRC 和中文 SRT", "lrc", "srt")
    p = command("terms", terms, "从日文 TXT、LRC、SRT 或 cues.json 提取本期术语提示", "source")
    p.add_argument("--glossary", choices=("merged", "base", "world"), default="merged",
                   help="默认 %(default)s。merged 合并提词，base 仅通用词库，world 仅世界观与游戏专名")
    p.add_argument("--episode", help="仅在指定本期期号时采用该期例外")
    p = command("suggest", suggestions, "按本期时间窗列出误听和画面边界候选，不改字幕", "cues", "rules")
    p.add_argument("--episode", required=True)
    p = command("doctor", doctor, "离线检查依赖版本、FFmpeg 滤镜和可选模型")
    p.add_argument("--models", type=Path, default=Path("models"))
    p = command("asr", evidence.transcribe, "日文转录、词级时间和 Silero 语音活动", "wav")
    p.add_argument("--model", default="base", help="多语种模型名或本地 CTranslate2 目录")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--end", type=float)
    o = command("ocr", evidence.ocr, "定时抽帧并识别原生日文", "video")
    o.add_argument("--every", type=float, default=2, help="采样间隔（秒）")
    s = command("speakers", evidence.speakers, "说话人分段或已知声音样本比对", "wav")
    s.add_argument("--count", type=int, help="已知人数，用于全轨分段")
    s.add_argument("--anchors", type=Path, help="已确认参考片段 JSON")
    s.add_argument("--cues", type=Path, help="要比对的字幕 JSON")
    for p in [s, o]:
        p.add_argument("--models", type=Path, default=Path("models"))
    p = command("draft", draft, "输出初始 ASS、SRT 和逐条校时说明", "cues")
    p.add_argument("--asr", type=Path, help="同一原片 asr 命令的输出目录")
    p.add_argument("--calibrate", action="store_true", help="采用有词级与 VAD 支持的局部建议")
    p.add_argument("--template", type=Path, help="只读取 ASS 的样式和分辨率")
    p.add_argument("--join", type=Path, help="已确认的相邻回合配对表 JSON")
    p.add_argument("--font", default="Microsoft YaHei")
    p = command("guard", guard, "保存人工稿快照，按字段检测候选稿中未获允许的变动", "manual", "candidate")
    p.add_argument("--allow", nargs="+", default=[], choices=[
        "timing", "text", "style", "inline", "comments", "template", "project"])
    p = command("audit", audit, "检查 UTF-8 ASS 并生成本地回听页", "ass")
    p.add_argument("--review", type=Path, help="同版 draft 的 review.json，校验文件指纹")
    p.add_argument("--srt", type=Path, help="核对正文和时轴，不含上方注释")
    p.add_argument("--ja", type=Path, help="在回听页列出与待核行时间相交的同版日文 cues.json")
    p.add_argument("--audio", type=Path, help="可选，按待核时间从原片或音轨截取本地 WAV")
    p.add_argument("--context", type=float, default=2, help="前后回听余量（秒）")
    p.add_argument("--note-style", action="append", default=["注释", "Default - 注释"],
                   help="附加的画面注释样式名，可重复提供")
    a = parser.parse_args()
    if a.command == "speakers":
        if bool(a.anchors) != bool(a.cues) or (not a.anchors and a.count is None):
            parser.error("请提供 --count 或成对提供 --anchors 和 --cues")
    if a.command == "draft" and a.calibrate and not a.asr:
        parser.error("--calibrate 需要 --asr")
    if a.out.exists():
        parser.error(f"输出目录已存在，请指定新目录以保留原稿：{a.out}")
    a.out.mkdir(parents=True)
    a.run(a)
    print("输出目录", a.out)


if __name__ == "__main__":
    main()
