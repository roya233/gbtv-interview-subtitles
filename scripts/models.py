"""Fetch verified OCR and speaker models only when explicitly requested."""
import argparse
import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

DET = "ch_PP-OCRv4_det_mobile.onnx"
REC = "japan_PP-OCRv4_rec_mobile.onnx"
VOICE = "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
SEG = "pyannote-segmentation-3.0.onnx"
ARCHIVE = "sherpa-onnx-pyannote-segmentation-3-0"
RAPID = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/"
SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
FILES = {
    DET: (RAPID + "det/" + DET, "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9"),
    REC: (RAPID + "rec/" + REC, "e1075a67dba758ecfc7ebc78a10ae61c95ac8fb66a9c86fab5541e33f085cb7a"),
    VOICE: (SHERPA + "speaker-recongition-models/" + VOICE,
            "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b"),
    SEG: (SHERPA + "speaker-segmentation-models/" + ARCHIVE + ".tar.bz2",
          "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"),
}


def check(name, data):
    allowed = {FILES[name][1]}
    if name == VOICE:  # Older export used for the original interviews
        allowed.add("aa3cfc16963a10586a9393f5035d6d6b57e98d358b347f80c2a30bf4f00ceba2")
    if hashlib.sha256(data).hexdigest() not in allowed:
        raise ValueError(f"{name} 的 SHA-256 不符，请检查文件或模型版本。")


def verified(folder, name):
    path = folder / name
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path}，请先按工具说明准备模型。")
    check(name, path.read_bytes())
    return str(path.resolve())


def fetch(folder, name):
    path = folder / name
    if path.exists():
        print("已校验", verified(folder, name))
        return
    print("下载", FILES[name][0], flush=True)
    with urllib.request.urlopen(FILES[name][0], timeout=90) as response:
        data = response.read(40_000_000)
    if name == SEG:
        if hashlib.sha256(data).hexdigest() != "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488":
            raise ValueError("分段模型压缩包校验失败")
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:bz2") as archive:
            data = archive.extractfile(ARCHIVE + "/model.onnx").read()
    check(name, data)
    with path.open("xb") as target:
        target.write(data)
    print("已校验", path)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("group", choices=["ocr", "speakers", "all"])
    p.add_argument("--dir", type=Path, default=Path("models"))
    args = p.parse_args()
    args.dir.mkdir(parents=True, exist_ok=True)
    for model in ([DET, REC] if args.group == "ocr" else
                  [VOICE, SEG] if args.group == "speakers" else FILES):
        fetch(args.dir, model)
