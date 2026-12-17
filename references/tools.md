# 工具安装与实操

**本 Skill 仅用于初步翻译、初步校对和制作初始时轴。实际使用时仍需对照原片进行一部分人工校对，并微调时轴。**

先选起点。下面命令均在解压后含 `SKILL.md` 的目录运行，示例文件名可以换成绝对路径。将 `work` 换成自己的本期工作目录。每条处理命令的 `-o` 都要指向新目录，失败后也请换个目录重试。时间单位为从当前版本原片开头算起的秒数。

| 任务 | 建议步骤 |
| --- | --- |
| 手头有日文 LRC 和中文 SRT | 1 → 2A → 4 → 5。只配对和导出时仅需安装 pysubs2。 |
| 只有原片 | 1 → 2B → 3 → 4 → 5。先用短样段确认听译和时轴。 |
| 已有人工校对稿 | 1 → [保护人工稿与检查差异](review.md) → 5。需要更多依据时另做 2B、3。 |

## 1. 安装与准备

建议使用 64 位 Python 3.11 至 3.13。示例以 Windows PowerShell 为主，先进入技能目录，再创建独立环境。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
python scripts/gbtv.py --help
python scripts/gbtv.py doctor --models models -o work/environment
```

如果 PowerShell 无法激活环境，直接把后续命令里的 `python` 换成 `.\.venv\Scripts\python.exe`。macOS 或 Linux 可用 `python3 -m venv .venv` 后执行 `source .venv/bin/activate`。各平台的模型、字体和二进制依赖可用性不同。

只做字幕配对和导出，可以在空环境里执行 `python -m pip install "pysubs2>=1.8,<2"`。完整环境见 [requirements.txt](../requirements.txt)。[工具清单](../README.md#工具清单)列出各项目来源。

**可选下载原片**。有本地文件就跳过。下载本人有权使用的 B 站视频时，换成目标分 P 的实际链接。视频和音频分离时请为 [yt-dlp](https://github.com/yt-dlp/yt-dlp#dependencies) 准备可在 PATH 中找到的 [FFmpeg 和 ffprobe](https://ffmpeg.org/download.html)。

```sh
python -m yt_dlp --no-playlist --no-overwrites -P downloads -o "interview.%(ext)s" --merge-output-format mp4 "视频链接"
```

确认实际扩展名、分辨率、片长、音轨及声画同步。不同集或分 P 请换输出名。登录信息只在本机使用，勿粘贴到提示词或提交到仓库。处理本地视频时脚本使用 imageio-ffmpeg，可用环境变量 `IMAGEIO_FFMPEG_EXE` 指定另一份带 [ASS 滤镜](https://ffmpeg.org/ffmpeg-filters.html#ass)、libx264 和 AAC 的 FFmpeg。示例使用第一条音轨，假定声画从同一零点开始。

## 2A. 已有 ChickenRice 日中稿

从 [ChickenRice 发布页](https://github.com/TransWithAI/Faster-Whisper-TransWithAI-ChickenRice/releases) 按上游说明选择带相应模型的转录或翻译包，分卷请下载完整。在 Windows 整合包内按说明将同一份原片拖到对应的 CPU 或 GPU 批处理上。已有输出可以直接使用，仓库不会安装或启动这些批处理。

```sh
python scripts/gbtv.py pairs "访谈.ja.lrc" "访谈.srt" -o work/pairs
```

日文 LRC 应为每行一个时间标签，如 `[00:02.40]こんにちは`，空歌词标记会跳过。中文 SRT 和 LRC 使用 UTF-8。核对非空行数和每条入点（误差至多 30 毫秒），不一致就停止。分别运行的转录和翻译可能断句不同，此时请先按实际发言重新对照，不能按行号强配。成功后以 `work/pairs/cues.json` 开始校对。若还要做词级核对，可同时执行 2B。

## 2B. 从原片生成日文与时轴依据

```sh
python scripts/gbtv.py prepare "访谈.mp4" -o work/audio
python scripts/gbtv.py asr work/audio/audio.wav --model base --end 100 -o work/sample
python scripts/gbtv.py asr work/audio/audio.wav --model base -o work/asr
```

第一条生成 16 kHz 单声道音轨。第二条仅适合至少 100 秒的视频，短视频可直接用第三条。默认使用 CPU。首次使用模型名时，[faster-whisper](https://github.com/SYSTRAN/faster-whisper#model-conversion) 会下载相应模型。可从 [多语种 base 模型目录](https://huggingface.co/Systran/faster-whisper-base/tree/main) 获取完整 CTranslate2 文件，包括权重、配置、词表和分词器。已有本地目录时使用下列方式复查疑点，时间仍按原片记录。

```sh
python scripts/gbtv.py asr work/audio/audio.wav --model "models/faster-whisper-base" --offline --start 72 --end 86 -o work/check72
```

- `cues.json` 包含日文、起止秒数和词级候选。默认 `zh` 为空。识别错误会影响时间定位，低声句尾、笑声和抢话尤其需要回听。
- `vad.json` 来自 faster-whisper 随附的 Silero 语音活动检测，记录人声候选区间。无需另装 PyTorch 或单独下载 Silero。
- `range.json` 记录分析范围、音轨时长和模型名。每次局部识别重新编号，请用时间定位，不要跨文件按编号替换。
- 可换较大的多语种模型。仅在已有匹配的 [CUDA 与 cuDNN 环境](https://github.com/SYSTRAN/faster-whisper#gpu) 时尝试 `--device cuda`。用相同片段对照结果，不把机器识别当作听清。

## 3. 画面与说话人（可选）

### 模型下载

```sh
python scripts/models.py all --dir models
```

只做其中一项可把 `all` 换为 `ocr` 或 `speakers`。下载器只取下表四个 ONNX 文件，校验 SHA-256 后写入，遇到不同内容的同名文件会停止。已下载文件可以从其他电脑复制到 `models/`。名称、来源和校验值见 [models.py](../scripts/models.py)，各模型按上游许可使用。Whisper 模型另按 2B 准备。

| 来源 | 本地文件及用途 |
| --- | --- |
| [RapidOCR 模型库](https://www.modelscope.cn/models/RapidAI/RapidOCR) | `ch_PP-OCRv4_det_mobile.onnx` 检测文字区域，`japan_PP-OCRv4_rec_mobile.onnx` 识别日文。 |
| [sherpa-onnx 声音模型](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) | `3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx` 提取音色特征。 |
| [sherpa-onnx 分段模型](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html) | 下载器从分段压缩包中读取 `model.onnx`，保存为 `pyannote-segmentation-3.0.onnx`。 |

### 原片日文

```sh
python scripts/gbtv.py ocr "访谈.mp4" --every 2 --models models -o work/screen
```

每两秒抽取一帧。查看 `frames/` 和 `ocr.jsonl` 中的采样时间、文字、坐标和分数。采样时间近似取窗口中点，短字幕可能漏掉。遇到题卡、吐槽或姓名条，请回看原图和连续画面，不能直接把 OCR 时间当作出入点。

### 分段与参考声音比对

已知有三位发言人时，可以先做分段。人数需按本期情况填写，留意画外旁白和预告。整段录音至少 10 秒。

```sh
python scripts/gbtv.py speakers work/audio/audio.wav --count 3 -o work/turns
```

`turns.json` 只给出时间和聚类编号。要核对发言人，另存 `work/anchors.json`，将下例姓名和秒数换成**本期已经确认的干净独白**。每段至少 1 秒，建议每人多选几段，至少两人。若没有可靠样本，请略过匹配。

```json
[
  {"speaker":"主持甲","start":12.1,"end":15.3},
  {"speaker":"嘉宾乙","start":22.5,"end":25.7}
]
```

```sh
python scripts/gbtv.py speakers work/audio/audio.wav --anchors work/anchors.json --cues work/asr/cues.json -o work/voice
```

也可用 `work/pairs/cues.json` 替换待核字幕。查看 `candidates.json` 中各人的余弦相似度，取每人最相似的至多两段参考求均值。小于 0.5 秒的短句留空。最高分只表示样本中最接近的人，未收录的新嘉宾也可能被错配。句内多人、笑声和模仿台词需另拆回合。结合连续口型和上下文确认后再写入 `speaker`。

## 4. 翻译、校时和导出

保留 2A 或 2B 的原始结果，把选定的 `cues.json` 复制为 `work/edit.json`。使用 `python scripts/gbtv.py terms work/edit.json --glossary merged -o work/terms` 提取本期词典。用法见[术语与回听工具](review.md)。如果使用 AI 助手，可以直接给它这个任务。

> 使用 gbtv-interview-subtitles。结合本期术语、姓名条、前后回合和说话人候选，逐条检查 work/edit.json。将日文初译为自然中文，已有中文时做初校，写入 zh。保留原始 id、ja、时间和 words。只在说话人有充分依据时填写 speaker。把不确定的音、指代、笑点和时轴另列待核，保留输入副本。

每条记录的基本结构如下。正文为纯文本，按入点排序，编号唯一。拆合前另存来源映射。一个发言回合只分配一种人物样式。按[断句规则](segmentation.md)确认要配对的回合后，可指定 [`--join` 和空白模板](review.md) 生成同条分色。

```json
[{"id":"U0001","start":2.4,"end":4.8,"ja":"こんにちは。","zh":"大家好。","speaker":"主持甲"}]
```

```sh
python scripts/gbtv.py draft work/edit.json -o work/first
python scripts/gbtv.py draft work/edit.json --asr work/asr --template "样式.ass" -o work/review
python scripts/gbtv.py draft work/edit.json --asr work/asr --template "样式.ass" --calibrate -o work/adjusted
```

1. 第一条可独立运行。生成 `draft.ass`（日文 Comment、中文 Dialogue）、`draft.srt` 和 `review.json`。若仍有空译文，缺译处暂显日文，文件名为 `needs-translation.*`。默认使用微软雅黑，缺少字体时可加 `--font "本机字体名"`。已有模板会优先使用同名样式，未知姓名采用临时描边色。
2. 第二条只列校时建议。没有样式参考可删去 `--template "样式.ass"`。先确认 `--asr` 和字幕对应**同一剪辑版本**。报告的 `original_cs`、`suggested_cs`、`output_cs` 分别表示原始、建议和输出的起止时间，单位为百分之一秒。
3. 第三条仅用于新初稿。加 `--calibrate` 才会套用建议。脚本在前后各半秒内查找唯一的完整日文词序列，结合语音活动检查首尾，局部调整入点或延长出点，尽量保留约 0.30 秒余量。无法唯一对应、重叠发言或证据不够时保留相应边界。复核报告中的短间隔、字速和拖音，按[工作流第七节](workflow.md)处理切镜、原生日文显隐和剩余间隔。

**人工稿保护**。`--template` 只读样式和画布参数。重新生成会丢失人工条目、句内标签、分色和拆合关系。继续人工稿时请在其副本上局部修改，只用这些工具收集依据和预览。

## 5. 回听与预览

```sh
python scripts/gbtv.py clip "访谈.mp4" --start 72 --end 86 -o work/listen
python scripts/gbtv.py clip "访谈.mp4" --start 72 --end 86 --ass work/first/draft.ass -o work/preview
```

得到原速 `listen.wav` 或带字幕的 `preview.mp4`。起止位置按原片时间填写，包含前后回合。检查首音、换人、句尾、遮挡和字体。若字幕偏移，先确认视频版本、音轨和剪辑起点。遇到方框字请安装合适字体或换模板。

## 6. 人工稿与校对交付

按[校对工具说明](review.md)执行 `guard` 和 `audit`。打开生成的 `index.html` 对照原片，导出本轮记录。人工编辑过 ASS 后，重新检查实际文件，避免混用带有旧版校验值的清单。

## 验证范围

运行 `python -m unittest discover -s tests -v` 可检查配对、导出、时间边界、术语、句内分色和旧稿保护。另运行 `python -m unittest discover -s glossary/world -v` 可检查专题词条、人物对照、别名与单期例外。测试使用合成字幕与随附词库，无需下载模型。

Windows、Python 3.13 和 CPU 环境下，第 394 回已有的 295 条日中机器稿用于测试配对和导出。原片前 100 秒用于测试转录、VAD、抽帧识别、说话人分段、候选比对及带字幕预览。另测了局部识别和模型下载。第 226、227、393、394 回的本地 ASS 用于检查解析和待核报告。第 394 回还用于比对人工改动、核对术语提取结果及测试回听页。上述测试只验证工具功能，未覆盖 ChickenRice 自身、GPU 或整期人工听校。仓库不含节目素材及声优参考音频。
