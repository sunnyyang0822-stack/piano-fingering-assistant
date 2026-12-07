# 第一轮 · PianoPlayer 原版基线

采用 #2 所需的可复现基线。团队按 #1 核对的正式乐句尚未收到。当前输入是项目原有的自编 6 小节冒烟谱，指定右手 part 0、staff 1、voice 1、第 2–5 小节（含首尾）。[原版任务 #2](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/2) · [正式谱任务 #1](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/1)

- [冒烟输入](smoke-input.xml)
- [原版实际输出](smoke-original.xml)
- [PianoPlayer MIT 许可证](../fingering/LICENSE-PianoPlayer)

上游干净检出位于提交 `6fb0e2114d7b21f75c0be5208172e1243a57323e`，包版本 3.0.2，MIT，Copyright (c) 2017 Marco Musy。独立工作树按固定提交安装依赖。没有复制上游源码或谱例。[上游提交](https://github.com/marcomusy/pianoplayer/commit/6fb0e2114d7b21f75c0be5208172e1243a57323e)

本次复测环境为 Windows x64、MSYS2 Python 3.12.12，rich 15.0.0、markdown-it-py 4.3.0、mdurl 0.1.2、Pygments 2.21.0。沿用已抓取的检出及已安装的纯 Python 依赖。原基线使用 Windows Python 3.12.10，复测 SHA-256 与原基线一致。

## 复现

在工作树根目录运行以下 PowerShell 命令，使用已安装的 Python 3.10+ 和 Git。第一个运行命令直接调用未修改的上游入口。

```powershell
$ppEnv = Join-Path ([IO.Path]::GetTempPath()) ('pianoplayer-env-' + [guid]::NewGuid())
python -m venv $ppEnv
$ppPython = Join-Path $ppEnv 'Scripts/python.exe'
& $ppPython -m pip install -r fingering/requirements.txt
& $ppPython -m pip check

$direct = Join-Path ([IO.Path]::GetTempPath()) 'piano-original-direct.musicxml'
$wrapped = Join-Path ([IO.Path]::GetTempPath()) 'piano-original-app.musicxml'
& $ppPython -c 'from pianoplayer.cli import main; raise SystemExit(main())' baseline/smoke-input.xml -r --manual-routing -rpart 0 --rstaff 1 --lstaff 2 -s 2 -n 4 -d 0 --hand-size M --chord-note-stagger-s 0.05 -z -o $direct
& $ppPython -m fingering baseline/smoke-input.xml --part 0 --staff 1 --voice 1 --start 2 --end 5 --output $wrapped
Get-FileHash -Algorithm SHA256 $direct, $wrapped, baseline/smoke-original.xml
```

直接调用两次和模块调用一次均得到已保存的 SHA-256 `74482d4d0c8021d776d072b3879e1c1ba5f5e916f681b5d8706c2aef72720a763`。上游参数启用右手、手动路由、自动搜索深度和 M 手型，关闭声音。上游会搜索目标小节之后的音符。历史测试中固定深度 5 只覆盖目标的 8/12 个新起音，模块在覆盖不全时明确报错。

## Agent C 接入

`python -m fingering INPUT --start 2 --end 5 --part 0 --staff 1 --voice 1 --output OUTPUT`

- 从工作树根目录调用或把项目根目录加到 Python 模块搜索路径。传参使用数组，输入与输出路径作为单个参数传入，支持空格和中文路径。
- 输入为未压缩的 `score-partwise` MusicXML（`.xml` 或 `.musicxml`）。目标 part 采用唯一且升序的整数小节编号。part 从 0 编号，staff 从 1 编号。缺省 staff 和 voice 视为 1。省略 `--voice` 时，指定谱表须能确定唯一声部。所选线条须无和弦、装饰音及时间重叠。
- `--start` 和 `--end` 是谱面小节编号并含两端。结果在指定输出路径，父目录需预先存在。指法使用标准 MusicXML `notations/technical/fingering`，延音只在真正起音处生成指法。
- 成功返回 0，stdout 输出一行 JSON，包含 `ok`、`mode`、`output`（绝对路径）、`part`、`staff`、`voice`、`start`、`end`、`notes`。可预期的读写、路由、输入或生成错误返回 1，stderr 输出 `{"ok":false,"error":"..."}`，参数错误沿用 argparse 的退出码 2。以退出码和 JSON 判断任务是否成功，失败时可能仍有上一次的输出文件。
- 包装层先校验谱表和声部，再用上游解析器和原版优化器。写回限定到目标新起音，以免上游整谱导出时清理另一只手已有的指法。已输入的 1–5 指法可作为锚点。

## 逐音核对

| 小节 | 音符与指法 | 其余事件 |
| --- | --- | --- |
| 2 | C5(2)、C5(2)、D5(3) | 两个各一拍的 C5 均保留。D5 之前的四分休止保留。 |
| 3 | E5(4)、G5(5)、F5(4) | 二分 F5 的延音起点保留。 |
| 4 | E5(3)、D5(2) | 跨小节 F5 续接一拍，写有停止延音，沿用原起音指法。D5 前四分休止保留。 |
| 5 | C5(1)、D5(2)、E5(3)、G5(5) | 四个音各一拍。 |

12/12 个目标起音各有一个 1–5 指法。第一轮基线记录中，输入及输出通过 MusicXML 4.0 XSD 校验，Verovio 6.4.1 导入并渲染了全部 12 个指法。移除新增指法及其空容器后比较整棵谱面树，音高、时值、重复音、休止、两种延音标记、谱表及小节边界一致。左手和第 1、6 小节无新指法。

人工核对临时参考谱和实际 Audiveris 导出的同样核对，见[Agent C 联调记录](omr-handoff.md)。
