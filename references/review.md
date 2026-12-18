# 初稿、人工改动与回听

**本 Skill 仅用于初步翻译、初步校对和制作初始时轴。实际使用时仍需对照原片进行一部分人工校对，并微调时轴。**

从含 `SKILL.md` 的目录运行。每次指定新的输出目录。下面的命令均可离线运行。只做术语提取和候选整理时，Python 标准库即可。字幕导出与终检安装 `pysubs2`，截取音频另装 `imageio-ffmpeg`。详见[安装步骤](tools.md)。

## 1. 按期提取术语

```sh
python scripts/gbtv.py terms "访谈.ja.lrc" -o work/terms
python scripts/gbtv.py terms work/edit.json --episode 394 -o work/ep394
python scripts/gbtv.py terms "访谈.ja.lrc" --glossary base -o work/general
python scripts/gbtv.py terms "访谈.ja.lrc" --glossary world -o work/world
```

`terms.json` 供初译参考，`counts.json` 列出命中次数。提供 UTF-8 日文 TXT、LRC、SRT 或含 `ja` 的字幕 JSON。输入真实期号，通用用法可省略期号。例子中「シェロカルテ」在通用提示中为「榭洛科特」，在第 393、394 回为「谢落科特」。单期译法不回写通用提示。

| 选项 | 检索范围 |
| --- | --- |
| `--glossary merged`（默认） | 同时检索两套词库。静态合并词典有 976 项。提词时将其中 17 个易歧义的旧提示列入语境核对。 |
| `--glossary base` | 只查 756 条通用译名。需要沿用旧版提词结果和输出格式时选此项。 |
| `--glossary world` | [世界观与游戏专名](../glossary/world/README.md)的 734 个词形。395 条可用于初译提示，339 条需另核语境。 |

`merged` 和 `world` 会额外生成 `term_review.json`，保留命中的原句、编号或时间点，区分提示、别名和语境词。比如「六竜」可提示「六龙」，「グラフェス」要结合卡池或线下活动的语境核对。记录可能含原片台词，请留在本地。

没命中时可打开[综合术语检索](../glossary/成品/术语检索.html)或[世界观与专名检索](../glossary/world/成品/世界观与专名检索.html)，查简称、异译和来源。角色名不能直接证明现场发言人身份。

## 2. 对照误听和画面边界

```sh
python scripts/gbtv.py suggest examples/asr.json examples/rules.json --episode demo -o work/hints
```

[模拟识别稿](../examples/asr.json)中的「ニア」可能是「ニーア」。按[单期规则示例](../examples/rules.json)记录期号、秒数、原词、候选和依据。只有整个发言落在指定时间窗内且原词命中，才列入 `suggestions.json`。规则与期号不符时停止。原文和校时数据保持不变。

画面边界需先看原片并记录。每个候选填写回合编号、`side`（入点 start 或出点 end）、`time`（原片秒数）、`speech`（实际首音和音尾）以及 `kind`（cut 为切镜，caption 为原生字幕显隐）。原生字幕只在内容已对应时填写 `same_content: true`。脚本不会自动检测切镜。超过 0.30 秒、截断发音、出现重叠等风险写入 `blocked`。即使为空也要核对前后回合，不可直接批量应用。

## 3. 快速接话和 ASS 分色

```sh
python scripts/gbtv.py draft examples/cues.json --template assets/gbtv.ass --join examples/joins.json -o work/sample
```

[样例](../examples/cues.json)有四个虚构回合。[配对表](../examples/joins.json)只把第二、三个回合配成一条。结果有三条中文 Dialogue 和四条日文 Comment，第二条的正文如下。

```ass
- 是尼娅。 {\r小野友树}- 哦！
```

第一人的样式在整行 Style 中，第二人的样式从其短横线开始。SRT 只保留纯文本。两条日文注释保留独立时间，中文显示使用首条入点和末条出点。查 `review.json` 中的 `output_cs` 与 `display_cs` 可分别回溯回合和显示时间，单位为百分之一秒。`display_id` 保留两个来源编号。

- 只有确认需要同条显示的相邻两句才写入配对表。声音重叠、跨行、不相邻、重复用号、说话人或翻译缺失时停止。相同人物配对不加短横线。
- 一条原始识别里实际有多人时，先按发言拆出子编号并核实各自的时间。不得按字数分时间。三人以上同条、特殊演出或复杂覆盖请在 ASS 副本里处理。参阅[断句规则](segmentation.md)。
- [空白模板](../assets/gbtv.ass)采用思源黑体 CN，字号 70，白字、描边 4、阴影 1，普通对白底部居中。缺字体请安装相应字体或修改模板副本。同名样式才会复用，临时人物色在检查清单中标出。样式名只代表排版。

## 4. 人工稿保护

先复制指定的人工稿保存为独立文件，编辑另一份副本。若本轮只允许调整对白时轴，运行下列命令。

```sh
python scripts/gbtv.py guard "人工稿.ass" "调整后.ass" --allow timing -o work/compare
```

`snapshot.ass` 是第一个文件的原始字节副本。`guard.json` 包含两份文件的 SHA-256、差异、允许项及被拦下的字段。省略 `--allow` 时保护全部字段。可组合授权范围，例如 `--allow timing text`。仅在确实授权对应改动时放行。

| 参数 | 对应内容 |
| --- | --- |
| `timing`、`text`、`style` | Dialogue 的起止时间、去除覆盖标签的文字、整行样式 |
| `inline` | 句内标签和相对正文的字符位置。改动前半句长度也可能触发，须核对颜色作用范围 |
| `comments` | Comment 的全部字段，含日文注释时间 |
| `template` | 画布、样式定义和其他非事件配置 |
| `project` | Aegisub 的 Project Garbage 工程信息，包括播放位置及媒体引用 |

结构变化、无法对应的增删拆合及无效时长会阻止通过。出现受保护变动时返回非零状态，原文件不变。先查报告与两份稿件，逐处人工接回修订。工具按事件顺序和字段比较，不会自动合并两个版本。两份稿件如有重排、重复事件或同数量拆合，仍须核对语义与编号映射。空行、换行符及 BOM 不参与字段比较，可通过文件指纹识别字节差异。

## 5. 检查 ASS 并生成本地回听页

```sh
python scripts/gbtv.py audit work/sample/draft.ass --srt work/sample/draft.srt --review work/sample/review.json -o work/check
python scripts/gbtv.py audit "人工稿.ass" --ja work/asr/cues.json --audio "访谈.mp4" --context 2 -o work/listen
```

只需 ASS 时删去其他输入参数。使用标准 UTF-8 ASS，包含 V4+ Styles 和标准 Events 字段顺序。打开输出中的 `index.html`，可按台词、样式、问题和进度筛选。选择同版原片即可定位回听，支持慢放。标记「已核」或「需修改」并写下建议，离开前导出 JSON。下次在同一报告导入，指纹不符会被拒绝。回听页显示提取的文本，须用 [clip](tools.md) 或字幕编辑器另查实际渲染。

- `audit.json` 收录源文件指纹、对白与注释数量、样式分布、结构错误以及分行待核项。样式未定义、空白、标签括号异常、无效时长等结构错误会返回非零状态。解析失败需先核对报错行。
- 字速超过每秒 4 字、同层对白重叠、短于 0.20 秒的正间隔、缺少分色及疑似残留日文等为复核提示。真实重叠和有意保留的日文需看语境。默认将「注释」「Default - 注释」排除在对白时序检查之外。可重复传入 `--note-style "其他注释样式"`。
- `--review` 只接收本版 `draft` 随同一 ASS 输出的清单。人工编辑后移除该参数，再检查当前 ASS。`--srt` 只适合同一版同顺序的纯对白。条数不同会停止逐条比对，时间或文字差异列为提示。
- `--ja` 可引用同一剪辑版本的日文转录，显示与待核行时间相交的候选。候选可能包含邻句，仅供回听。已有 ASS 中可对应的 Comment 仍独立保留。页面不会新增或改写人工稿注释。
- `--audio` 从第一条音轨截取待核 WAV，默认前后各 2 秒，邻近片段可共用音频。保留页面旁的 `audio` 目录。省略时可直接在页面选本地视频或音轨。命令不会上传媒体。
- 本地报告、快照、回听片段、导出记录可能含台词、路径和原声，请按项目权限保管。公开仓库只包含工具、空白样式、演示输入和术语资料。

## 6. 检查本机环境

```sh
python scripts/gbtv.py doctor --models models -o work/env
```

`environment.json` 记录 Python 与安装包版本、FFmpeg 的 ass、fps、setpts 滤镜和四个可选 ONNX 模型文件校验结果。缺失的工具按本期用途补齐。运行环境仍要用实际短片测试，尤其是字体、收音、显卡和识别质量。
