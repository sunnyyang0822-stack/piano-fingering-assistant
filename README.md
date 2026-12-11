# 面向钢琴初学者的拍谱与自动指法标注工具

面向钢琴初学者的拍谱与自动指法标注实训项目。

## 启动钢琴指法助手

安装原生 Python 3.12 x64、Git，以及 [Audiveris 5.11.0 的 Windows Console 版](https://github.com/Audiveris/audiveris/releases/tag/5.11.0)。Audiveris 自带 Java。若程序不在默认安装位置或 PATH 中，在 PowerShell 里将 `$env:PIANO_AUDIVERIS` 设为实际 `Audiveris.exe` 的绝对路径。项目也会查找 `.piano-runtime/audiveris/Audiveris.exe`。

```powershell
python -m venv .piano-runtime/venv
& .\.piano-runtime\venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.piano-runtime\venv\Scripts\python.exe -m server
```

打开 [本地钢琴指法助手](http://127.0.0.1:8000/)，上传一页印刷钢琴谱图片，选连续 4–8 小节并选择手别和指法版本。原版复用下文固定提交的 PianoPlayer。初学者版使用固定的指法代价，优先保持手位，并用相邻音和和弦约束选择手指。识谱使用 Audiveris 的本地批处理，PDF 和一行预览都由同一份写回后的完整 MusicXML 排版生成。服务仅监听回环地址，关闭后清理本次运行的上传及生成缓存。

## PianoPlayer 原版基线

首轮覆盖右手单声部。团队人工核对谱仍待交付，本记录使用自编的 6 小节 MusicXML，右手目标为第 2–5 小节。第 1、6 小节及左手谱表用于检查标注范围。正式验收使用团队提供的同一份 MusicXML 重新生成基线，供后续与初学者规则版逐小节比较。 [验收样例 #1](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/1) · [原版基线 #2](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/2) · [规则改进 #5](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/5)

### 上游版本与复用范围

上游 URL 为 `https://github.com/marcomusy/pianoplayer`。固定未打标签的 3.0.2 源码提交 `6fb0e2114d7b21f75c0be5208172e1243a57323e`，版本号来自该提交的 `pyproject.toml`。该提交使用 MIT 许可证，版权声明为 Copyright (c) 2017 Marco Musy。直接从固定提交安装并调用上游包，本轮无需复制或修改上游源码。 [提交](https://github.com/marcomusy/pianoplayer/commit/6fb0e2114d7b21f75c0be5208172e1243a57323e) · [README](https://github.com/marcomusy/pianoplayer/blob/6fb0e2114d7b21f75c0be5208172e1243a57323e/README.md) · [许可证](https://github.com/marcomusy/pianoplayer/blob/6fb0e2114d7b21f75c0be5208172e1243a57323e/LICENSE) · [依赖声明](https://github.com/marcomusy/pianoplayer/blob/6fb0e2114d7b21f75c0be5208172e1243a57323e/pyproject.toml)

| 上游源码路径 | 原版调用链中的职责 |
| --- | --- |
| `pianoplayer/cli.py` | `main` 接收右手、part、staff、小节范围和搜索参数，调用 `core.annotate`。 |
| `pianoplayer/core.py` | `load_note_sequences` 读谱，经 `_resolve_musicxml_routing` 与 `_filter_noteseq_by_staff` 选右手 part 和 staff。接着调用 `generate_hands`、`write_annotated_output`。part 从 0 编号，staff 从 1 编号。 |
| `pianoplayer/scorereader.py` | `reader` 将选定的 part 交给 `noteseq_from_part`。 |
| `pianoplayer/musicxml_io.py` | `parse_musicxml` 用标准库 ElementTree 读谱，`noteseq_from_part` 建立打键序列。写回时 `annotate_part_with_fingering` 按事件顺序和 staff 消费同一序列，跳过休止与延音续接，由 `_set_note_fingering` 写入对应音符的 `notations/technical/fingering`，最后 `ScoreInfo.write` 导出。 |
| `pianoplayer/hand.py` | `Hand.generate` 按小节范围处理右手音符，`optimize_seq` 在前瞻窗口内搜索指法，使用 `ave_velocity` 评估运动代价。 |
| `pianoplayer/models.py`、`pianoplayer/errors.py`、`pianoplayer/__init__.py` | 音符和配置模型、异常类型及包元数据。 |

这条链路需要 Python 3.10+，直接依赖为 `rich>=13.0.0`，实际运行版本见下方命令。音乐解析和写回使用 Python 标准库。GUI、MIDI、播放、3D 和 Web 扩展均未启用，MuseScore 不参与原版生成。同一 staff 内的多声部没有独立 voice 选择参数，首版目标因此限定为右手单声部。

上游样例的授权按具体文件核查。`scores/bach_invention4.xml` 的文件内声明指向 Mutopia 公有领域版本，`scores/mozart_sonfacile.mxl` 内部的 `score.xml` 标明 CC BY-SA 3.0，其他已检查的样例缺少明确的文件级再分发声明。本项目的输入为专门编写的合成谱例，输出由该输入直接生成，仓库交付仅包含这两份谱件。 [上游样例目录](https://github.com/marcomusy/pianoplayer/tree/6fb0e2114d7b21f75c0be5208172e1243a57323e/scores)

### 复现命令

在项目根目录用 PowerShell 执行。实测环境为 Windows x64（10.0.26300）、Python 3.12.10、pip 25.0.1、Git 2.55.0.windows.3。克隆、虚拟环境及两次运行产物放在系统临时目录。

```powershell
$ppWork = Join-Path ([IO.Path]::GetTempPath()) ('pianoplayer-baseline-' + [guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $ppWork | Out-Null
$ppSrc = Join-Path $ppWork 'upstream'
$ppVenv = Join-Path $ppWork 'venv'
git clone https://github.com/marcomusy/pianoplayer $ppSrc
git -C $ppSrc checkout --detach 6fb0e2114d7b21f75c0be5208172e1243a57323e
py -3.12 -m venv $ppVenv
& (Join-Path $ppVenv 'Scripts/python.exe') -m pip install $ppSrc 'rich==15.0.0' 'markdown-it-py==4.3.0' 'mdurl==0.1.2' 'Pygments==2.21.0'
& (Join-Path $ppVenv 'Scripts/python.exe') -m pip check

$ppCli = Join-Path $ppVenv 'Scripts/pianoplayer.exe'
$ppInput = (Resolve-Path 'baseline/smoke-input.xml').Path
$ppArgs = @($ppInput, '-r', '--manual-routing', '-rpart', '0', '--rstaff', '1', '--lstaff', '2',
    '-s', '2', '-n', '4', '-d', '0', '--hand-size', 'M', '--chord-note-stagger-s', '0.05', '-z')
$ppOutput = Join-Path $ppWork 'smoke-original.xml'
$ppRepeat = Join-Path $ppWork 'smoke-repeat.xml'
& $ppCli @ppArgs -o $ppOutput
& $ppCli @ppArgs -o $ppRepeat
Get-FileHash -Algorithm SHA256 $ppOutput, $ppRepeat
```

两次原版输出的 SHA-256 均为 `74482d4d0c8021d776d072b3879e1c1ba5f5e916f681b5d8706c2aef72720a763`。已保存[冒烟输入](baseline/smoke-input.xml)和[原版输出](baseline/smoke-original.xml)。

### 冒烟结果

输入和输出均通过 MusicXML 4.0 XSD 校验。Verovio 6.4.1 实际导入输出，渲染为一页，SVG 中 12 个指法与 XML 中的顺序一致。逐音核对后移除新增指法，规范化比较两份 XML 的整棵谱面树，音符顺序、音高、时值、休止、小节、谱表和两种延音标记均一致。 [MusicXML 4.0 XSD](https://www.w3.org/2021/06/musicxml40/listings/musicxml.xsd/)

| 小节 | 右手结果 |
| --- | --- |
| 2 | 两个连续四分音符 C5 分别标 2、2，四分休止保留，D5 标 3。 |
| 3 | E5、G5、F5 分别标 4、5、4，二分音符 F5 保留延音起点。 |
| 4 | 四分音符 F5 保留延音终点，不重复标指法。E5 标 3，四分休止保留，D5 标 2。 |
| 5 | C5、D5、E5、G5 分别标 1、2、3、5。 |

目标范围的 12 个新起音全部各有一个 1–5 指法。两处右手休止、延音续接、左手谱表和第 1、6 小节均无新增指法。命令摘要里的 `notes=14` 是整条右手搜索序列长度，含范围外两个音，应以导出的逐音核对结果统计覆盖率。

### 已知问题与正式验收

- 首次以固定深度 `-d 5` 运行成功但只导出 8/12 个指法，第 5 小节全缺。自动路由下重跑同样缺失，逐音 CSV 显示这 4 个音的内部指法为 0。固定深度 6、7、8、9 重跑，覆盖率分别为 9/12、10/12、11/12、12/12。源码中的尾部逻辑会复用前瞻数组，而较浅的固定深度会留下零值，写回时会跳过这些值。本轮固定使用自动深度 `-d 0`，在本样例上重复两次均为 12/12；正式验收继续逐音检查覆盖率。
- 上游搜索可前瞻到目标小节之外。后续两版对比需使用相同的完整输入、右手路由、小节范围和可比的配置。已有指法的输入还涉及上游锚点和另一只手指法清理行为，正式验收样例到位后核对；本轮合成谱没有预置指法。
- #1 的人工核对谱到位后，核对正式乐句的音高、节奏、边界、重复音、休止和跨小节延音，再保存该曲的原版基线。换位、休止换位和关键穿指位置由 #5 对照验证。
