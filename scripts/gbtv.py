"""GBTV subtitle workbench. All outputs go to a new directory."""
import argparse
from pathlib import Path

import evidence


def draft(a):
    from draft import build
    build(a)


def main():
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
    p.add_argument("--font", default="Microsoft YaHei")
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
