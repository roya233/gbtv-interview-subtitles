"""Read local source material and produce review evidence."""
import json
import math
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from models import DET, REC, SEG, VOICE, verified


def dump(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def ff(*args, cwd=None):
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner",
                    "-loglevel", "error", "-n", *map(str, args)], cwd=cwd, check=True)


def prepare(a):
    ff("-i", a.video.resolve(), "-map", "0:a:0", "-vn", "-ac", 1, "-ar", 16000,
       "-c:a", "pcm_s16le", a.out / "audio.wav")


def excerpt(a):
    if not (0 <= a.start < a.end < math.inf):
        raise ValueError("检查片段的起止秒数")
    if a.ass is None:
        ff("-ss", a.start, "-i", a.video.resolve(), "-t", a.end-a.start,
           "-map", "0:a:0", "-c:a", "pcm_s16le", a.out / "listen.wav")
        return
    # A simple relative filter path avoids drive letter, space and quote escaping.
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(a.ass, Path(tmp) / "draft.ass")
        vf = f"setpts=PTS-STARTPTS+{a.start}/TB,ass=draft.ass,setpts=PTS-STARTPTS"
        ff("-ss", a.start, "-i", a.video.resolve(), "-t", a.end-a.start,
           "-map", "0:v:0", "-map", "0:a:0", "-vf", vf, "-c:v", "libx264",
           "-preset", "fast", "-crf", 20, "-pix_fmt", "yuv420p", "-c:a", "aac",
           (a.out / "preview.mp4").resolve(), cwd=tmp)


def audio(path):
    import numpy as np
    with wave.open(str(path), "rb") as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
            raise ValueError("请先用 prepare 转换为 16 kHz 单声道 PCM16")
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype("float32") / 32768


def transcribe(a):
    from faster_whisper import WhisperModel
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    samples = audio(a.wav)
    duration = len(samples) / 16000
    end = duration if a.end is None else a.end
    if not 0 <= a.start < end <= duration:
        raise ValueError(f"检查识别范围，音轨时长 {duration:.3f} 秒")
    offset = int(a.start * 16000)
    part = samples[offset:round(end*16000)]
    vad = get_speech_timestamps(part, VadOptions(threshold=.45, neg_threshold=.22,
        min_speech_duration_ms=100, min_silence_duration_ms=128, speech_pad_ms=0))
    dump(a.out / "vad.json", [{k: (offset+x[k])/16000 for k in ("start", "end")} for x in vad])
    model = WhisperModel(a.model, device=a.device,
                         compute_type="int8" if a.device == "cpu" else "float16",
                         local_files_only=a.offline)
    segments, _ = model.transcribe(part, language="ja", task="transcribe", beam_size=5,
        word_timestamps=True, condition_on_previous_text=False, vad_filter=False)
    rows = []

    def bounds(x):
        return dict(start=round(offset/16000+x.start, 3),
                    end=round(min(end, offset/16000+x.end), 3))

    for i, s in enumerate(segments, 1):
        if s.start >= s.end or s.start >= len(part)/16000 or not s.text.strip():
            continue
        words = [dict(**bounds(w), word=w.word, probability=round(w.probability, 4))
                 for w in s.words or [] if w.end > w.start and w.start < len(part)/16000]
        rows.append(dict(id=f"U{i:04}", **bounds(s), ja=s.text.strip(), zh="",
                         speaker="", words=words))
    dump(a.out / "cues.json", rows)
    dump(a.out / "range.json", dict(start=a.start, end=end, duration=duration,
                                    model=Path(a.model).name))
    if not rows:
        raise ValueError("未识别到台词，请检查音轨、范围和模型")
    print(f"日文 {len(rows)} 段，语音活动 {len(vad)} 段，时间为原片秒数")


def pairs(a):
    import pysubs2
    jp = []
    for line in a.lrc.read_text(encoding="utf-8-sig").splitlines():
        m = re.fullmatch(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", line.strip())
        if m and m[3].strip():
            jp.append((int(m[1])*60+float(m[2]), m[3].strip()))
    zh = pysubs2.load(str(a.srt), encoding="utf-8-sig", format_="srt")
    if not jp or len(jp) != len(zh):
        raise ValueError(f"日文 {len(jp)} 行，中文 {len(zh)} 条，请先核对漏行或版本")
    rows = []
    for i, ((t, ja), event) in enumerate(zip(jp, zh), 1):
        if abs(round(t*1000)-event.start) > 30:
            raise ValueError(f"第 {i} 条日中入点相差超过 30 ms，停止自动配对")
        rows.append(dict(id=f"U{i:04}", start=event.start/1000, end=event.end/1000,
                         ja=ja, zh=event.plaintext.strip(), speaker=""))
    dump(a.out / "cues.json", rows)
    print(f"已配对 {len(rows)} 条，请核对翻译")


def ocr(a):
    from rapidocr import RapidOCR, OCRVersion, ModelType
    if not 0 < a.every < math.inf:
        raise ValueError("采样间隔必须大于零")
    params = {"Global.use_cls": False, "Global.log_level": "error",
              "Global.text_score": .4, "Rec.lang_type": "japan",
              "EngineConfig.onnxruntime.intra_op_num_threads": 2}
    for key, name in [("Det", DET), ("Rec", REC)]:
        params[key+".ocr_version"] = OCRVersion.PPOCRV4
        params[key+".model_type"] = ModelType.MOBILE
        params[key+".model_path"] = verified(a.models, name)
    engine = RapidOCR(params=params)
    frames = a.out / "frames"
    frames.mkdir()
    ff("-i", a.video.resolve(), "-vf", f"fps=1/{a.every}", "-q:v", 2, frames / "%07d.jpg")
    paths = sorted(frames.glob("*.jpg"))
    if not paths:
        raise ValueError("未抽到画面，请缩短 --every")
    with (a.out / "ocr.jsonl").open("x", encoding="utf-8") as f:
        for i, path in enumerate(paths):
            result = engine(str(path))
            row = dict(frame="frames/"+path.name, approx_sec=round((i+.5)*a.every, 3),
                       items=result.to_json() or [])
            print(json.dumps(row, ensure_ascii=False), file=f)
    print(f"已检查 {len(paths)} 帧")


def speakers(a):
    import numpy as np
    import sherpa_onnx as so
    samples = audio(a.wav)
    emb = so.SpeakerEmbeddingExtractorConfig(model=verified(a.models, VOICE), num_threads=2)
    if a.count is not None:
        if a.count < 1 or len(samples) < 160000:
            raise ValueError("分段需要正数人数和至少 10 秒的录音")
        config = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=verified(a.models, SEG), window_shift_ratio=.2), num_threads=2),
            embedding=emb, clustering=so.FastClusteringConfig(num_clusters=a.count),
            min_duration_on=.2, min_duration_off=.25)
        if not config.validate():
            raise ValueError("请核对分段模型和人数")
        diarizer = so.OfflineSpeakerDiarization(config)
        turns = diarizer.process(samples).sort_by_start_time()
        dump(a.out / "turns.json", [dict(start=t.start, end=t.end, cluster=t.speaker)
                                    for t in turns])
    if not a.anchors:
        return
    extractor = so.SpeakerEmbeddingExtractor(emb)

    def embed(r):
        start, end = r["start"], r["end"]
        if not 0 <= start < end <= len(samples)/16000 + .001:
            raise ValueError(f"时间超出音轨 {start}–{end}")
        stream = extractor.create_stream()
        stream.accept_waveform(16000, samples[round(start*16000):round(end*16000)])
        stream.input_finished()
        if not extractor.is_ready(stream):
            raise ValueError(f"片段太短 {start}–{end}")
        x = np.asarray(extractor.compute(stream))
        return x / max(np.linalg.norm(x), 1e-8)

    refs = {}
    for row in load(a.anchors):
        if not row["speaker"].strip() or row["end"] - row["start"] < 1:
            raise ValueError("参考片段需要姓名和至少 1 秒独白")
        refs.setdefault(row["speaker"], []).append(embed(row))
    if len(refs) < 2:
        raise ValueError("至少提供两位发言人的参考片段")
    out = []
    for cue in load(a.cues):
        scores = {}
        if cue["end"] - cue["start"] >= .5:
            v = embed(cue)
            for name, vectors in refs.items():
                sims = sorted((float(v @ ref) for ref in vectors), reverse=True)
                scores[name] = round(sum(sims[:2])/len(sims[:2]), 4)
        out.append(dict(id=cue["id"], start=cue["start"], end=cue["end"],
                        candidate=max(scores, key=scores.get) if scores else None,
                        cosine=scores))
    dump(a.out / "candidates.json", out)
