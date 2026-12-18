# GBTV 声优访谈中文字幕

> [!IMPORTANT]
> **本 Skill 仅用于初步翻译、初步校对和制作初始时轴。实际使用时仍需对照原片进行一部分人工校对，并微调时轴。**

这套 Agent Skill 把《碧蓝幻想》GBTV 声优访谈的字幕制作经验整理成可复用的工作流。你可以从日语视频开始做一份带声优分色的中文 ASS 初稿，也可以接着已有的人工稿处理，或只核对一句听不清的对话。

**[下载 ZIP](https://github.com/roya233/gbtv-interview-subtitles/archive/refs/heads/main.zip)** ・ [启动模板](references/prompts.md) ・ [完整工作流](references/workflow.md) ・ [断句与分色](references/segmentation.md) ・ [声优与角色指代](references/context.md)

**[安装环境、下载模型与命令示例](references/tools.md)** ・ [工具清单](#工具清单) ・ [脚本](scripts)

## 术语库与字幕模板

解压 ZIP 后，打开 [世界观与专名检索.html](glossary/world/成品/世界观与专名检索.html) 查「十贤者」「阿卡姆」「六龙」等专名，或打开 [术语检索.html](glossary/成品/术语检索.html) 查角色、剧情章节和技能。两个页面都能离线打开，从日文稿提取本期提示。

也可以单独保存[世界观与专名检索页](https://raw.githubusercontent.com/roya233/gbtv-interview-subtitles/main/glossary/world/成品/世界观与专名检索.html)或[综合术语检索页](https://raw.githubusercontent.com/roya233/gbtv-interview-subtitles/main/glossary/成品/术语检索.html)，用浏览器打开下载的 HTML 文件。

| 资源 | 用法 |
| --- | --- |
| [GBF 世界观与游戏专名](glossary/world/README.md) · [完整 JSON](glossary/world/成品/gbf_world.json) | 734 个日文词形，其中 395 条用于初译提示，339 条需按语境核对。与原库有重合，新增 345 个日文词形。 |
| [人物对照](glossary/world/成品/专题对照.tsv) · [专名与异译](glossary/world/成品/专名与异译.tsv) | 反查十贤者与召唤石、十天众与天星器、十二神将与生肖、六龙与属性，共 38 组。 |
| [合并提示词典](glossary/world/成品/gbtv_merged.json) · [仅新增提示](glossary/world/成品/new_hints.json) | 保留 756 条通用译名，新增 220 条，共 976 条。提词时单列有歧义的简称和异译，结合本期原片复核。 |
| [BLHXFY 扩展术语库](glossary/README.md) | 6,318 条日中记录，覆盖 6,091 个日文词形，另有 2,530 条中文技能索引。 |
| [通用提示词典](glossary/成品/gbf_terms_expanded.json) · [单期例外](glossary/成品/episode_overrides.json) | 756 条通用提示，保留原 105 条译法。新增候选尚未逐条人工核对。指定期号后才采用对应例外。 |
| [GBTV 空白 ASS](assets/gbtv.ass) · [配对示例](examples/joins.json) | 1920 × 1080，思源黑体 CN，12 种样式。两人快速接话可在同一行切换描边色。 |
| [人工稿保护、终检和回听](references/review.md) | 对比人工稿与候选稿，核对 ASS、SRT，生成本地待核页，回听原片并导出校对记录。 |

术语库中的 BLHXFY 汉化数据由 [BLHXFY-Group / BLHXFY 及贡献者](https://github.com/BLHXFY-Group/BLHXFY/tree/58261799552db40ad5e299214bd9b73166daee89/data)提供。提取、筛选、合并和标注后的相关数据沿用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)。[来源、修改方法及重建说明](glossary/README.md)随数据保留。

## 怎样使用

在字幕项目根目录运行以下命令，或把 ZIP 解压后的文件夹改名为 `gbtv-interview-subtitles`，放入项目的 `.agents/skills/` 目录。确保 [SKILL.md](SKILL.md) 位于该文件夹的第一层。

```sh
git clone https://github.com/roya233/gbtv-interview-subtitles.git .agents/skills/gbtv-interview-subtitles
```

重新打开项目，把下面的文件名和处理范围换成自己的。若工具没有自动识别技能，可以直接让它读取上述目录中的 `SKILL.md`。

> 请用 $gbtv-interview-subtitles 处理「访谈.mp4」的前两分钟，参考「样式.ass」。先给我一份中文 ASS 待复核稿，列出听不清的日文、说话人存疑的短句和需要手调的时间点。

| 手头的素材 | 可以怎么做 |
| --- | --- |
| 原片，可选日文转录、术语表或参考 ASS | 按本期自我介绍和姓名条建立人物表，分清接话顺序，初译、初校并制作初始时轴。 |
| 原片和人工改过的 ASS | 说明哪些内容已经确认。例如只修句尾出点，保留正文、分色、拆合和注释。 |
| 一句日文或字幕片段 | 结合前后文判断语气和指代，给出候选译法。只有文字时，保留听辨和时轴疑点。 |

## 从素材到初稿

- **已有 ChickenRice 输出**。用 `pairs` 核对并配对日文 LRC 与中文 SRT，检查中文译文和人物归属后用 `draft` 导出字幕。
- **只有视频**。用 `prepare` 提取音频，`asr` 生成日文转录、词级时间与语音活动区间。再让 AI 助手结合上下文初译，或自行填写译文。脚本不会自动把日文翻成中文。
- **已有人工 ASS**。可以用 `clip` 直接截取试听或带字幕预览，用 `asr` 复查一段。请保留原稿，`draft --template` 只借用样式和画布设置。

下载后先看[工具安装与实操](references/tools.md)。原片、字体、模型权重和 ChickenRice 整合包按需另备。交付时请说明未能听辨、定位或渲染的部分。

### 用示例试跑

在仓库根目录执行。示例对白和时间均为演示编写，只借用样式名。无需原片或模型即可生成初稿和回听清单。

```sh
python -m pip install "pysubs2>=1.8,<2"
python scripts/gbtv.py terms examples/cues.json -o work/terms
python scripts/gbtv.py draft examples/cues.json --template assets/gbtv.ass --join examples/joins.json -o work/demo
python scripts/gbtv.py audit work/demo/draft.ass --srt work/demo/draft.srt --review work/demo/review.json -o work/check
```

`terms` 默认同时查通用词库和世界观与游戏专名库，等同于 `--glossary merged`。在 `work/terms/terms.json` 查看初译提示，在 `work/terms/term_review.json` 核对原句、别名和歧义词。核对记录可能含原片台词，请留在本地。旧项目只查通用词库时加 `--glossary base`，只查专题时加 `--glossary world`。

打开 `work/demo/draft.ass` 查看同条分色，打开 `work/check/index.html` 查看问题和记录区。实际校对时可在页面选择本地原片。每次运行请指定新输出目录。

## 工具清单

| 工具或模型 | 在本流程中的用途 |
| --- | --- |
| [Faster-Whisper-TransWithAI-ChickenRice](https://github.com/TransWithAI/Faster-Whisper-TransWithAI-ChickenRice) | 可选的外部整合工具。生成日文转录和中文初译，`pairs` 导入同源的日文 LRC 与中文 SRT。 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | `asr` 独立转录日文、定位词级时间、复查疑点片段。 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | 按需获取有权下载的 B 站视频，已有本地原片可跳过。 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | `speakers` 进行说话人分段、聚类和音色特征提取。 |
| [3D-Speaker](https://github.com/modelscope/3D-Speaker) | 提供 CAMPPlus 模型，比较本期参考音频和待核回合。 |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | `ocr` 识别画面日文、姓名条和题卡。 |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | 提供 PP-OCRv4 检测与日文识别模型，通过 RapidOCR 加载 ONNX 版本。 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | 通过 faster-whisper 提取语音活动区间，辅助发现提前出字和句尾截断。 |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg)／[libass](https://github.com/libass/libass) | `prepare`、`ocr` 和 `clip` 提取音轨、抽帧、截取试听片段及渲染 ASS 预览。 |
| [pysubs2](https://github.com/tkarabela/pysubs2) | 新增的字幕读写工具。`draft` 导出带日文注释的 ASS 和纯文本 SRT。 |

## 拿到初稿后怎么校对

1. **听原声**。对照待核清单回听相关片段。特别留意多人抢话、画外附和、专名和笑点。画面日文可能只是节目组的概括。
2. **核对译文与分色**。声优读来信时，句中的“我”可能指写信人。核对引语、角色和本人，再检查每个回合的描边色。
3. **微调时轴**。对照首音、轻声句尾、拖音和下一人的起音调整入点与出点。切镜和原生日文显隐只作辅助，避免提前出字或截掉尾音。
4. **按实际画面回放**。检查断句、字速、意外换行和遮挡。待核清单只收录已发现的问题，清单为空时也建议抽查快节奏对话。

默认交付中文 ASS 待复核稿、修改说明和待核清单。另需纯文本字幕时可加导出 SRT，声优分色与局部样式请以 ASS 为准。
