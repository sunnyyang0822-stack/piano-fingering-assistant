# 面向钢琴初学者的拍谱与自动指法标注工具

在本机上传单页 PNG/JPG 乐谱。识谱后可预览谱面，选择连续 4–8 小节，生成仅右手、仅左手或双手的原版与初学者指法。MusicXML 和 PDF 均保留完整乐谱。

## Windows 启动

安装 Python 3.10+、Audiveris 5.11.0 Windows Console 版和 MuseScore Studio 4。PianoPlayer 使用团队验证的上游提交。项目内可使用以下 PowerShell 命令安装到虚拟环境。

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r fingering/requirements.txt
& .\.venv\Scripts\python.exe -m pip install -r omr/requirements.txt
```

执行 `powershell.exe -NoProfile -File .\launch.ps1`，会打开 Edge 应用窗口并连接 `http://127.0.0.1:8765/`。桌面快捷方式可使用同一启动命令和项目工作目录。在机器上的安装路径与默认路径不同时，把以下内容保存在工作树根目录的 `launch.local.psd1`，填写实际路径。

```powershell
@{
    PYTHON_EXE      = 'C:\path\to\python.exe'
    AUDIVERIS_EXE   = 'C:\path\to\Audiveris.exe'
    MUSESCORE_EXE   = 'C:\path\to\MuseScore4.exe'
    TESSDATA_PREFIX = 'C:\path\to\tessdata'
}
```

如指定 `PYTHON_EXE`，请选择已安装两份依赖清单的环境。手别识别所需的英语模型 `eng.traineddata` 放入 `TESSDATA_PREFIX`。安装及复验方法见[手别与漏行说明](omr/issue9.md)。如果本机 Java 可用内存不足，可在本机配置内设置 `_JAVA_OPTIONS = '-Xms32m -Xmx320m -XX:+UseSerialGC -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1'`。修改配置后，关闭原有服务进程并重新启动。日志位于 `%LOCALAPPDATA%\PianoFingeringAssistant`。本机图像、XML 和 PDF 转换使用临时目录，请求结束后清理。

## 调用约定

- **A · 识谱**：使用 [`omr/recognize.py`](omr/README.md) 识别单页 PNG/JPG。页面显示导出 XML 的实际小节编号，选段以 part 内从 1 开始的文档顺序表示。
- **B · 指法**：选段位置映射为实际小节号。用 [`python -m fingering`](baseline/issue10/README.md) 传入源 MusicXML、各手的 part、staff、voice、起止小节和版本。双手共用小节范围。两手均逐音核验成功后，页面提供一份含两手指法的 MusicXML 和相应 PDF。
- 双谱表默认上方右手、下方左手。识谱 MusicXML 中读取到的明确手别文字优先，包括 `R.H.`、`L.H.`、`m.d.`、`m.g.`、`m.s.` 及「右手」「左手」。单谱表可明确选择仅左手或仅右手。有多个候选时请选择对应谱表和声部。每只手使用一条单声部，手别冲突或选段不匹配时暂不生成。
- 页面「核对成功」表示后台逐音核对了算法指法和 MusicXML 写回。截图识别完成时显示「已识谱」。截图和识谱是否一致须有独立参考才能验证。
- **PDF 与下载**：MusicXML 下载使用 B 的原始输出字节。MuseScore 先用 `MuseScore4.exe -o score.mscz score.musicxml` 导入这份原始 MusicXML，再用 `MuseScore4.exe -S print-a4.mss -o score.pdf score.mscz` 套用 A4 纸型。临时 MSCZ 会自动清理。如果 PDF 导出失败，仍可下载已生成的 MusicXML。排版预览使用同一纸型。

## 验收样例

上传 [A 的单页截图](omr/fixtures/score.png)，选择第 2–5 小节，依次试用仅右手、仅左手和双手。每种手别分别生成原版及初学者版，等待「核对成功」后下载两种格式。该样例自动匹配右手谱表 1、声部 1，左手谱表 2、声部 5。两版各标右手 12 个、左手 4 个起音。见[桌面验收](docs/acceptance/hands.md)和 [B 的双手差异样例](baseline/issue10/README.md)。人工标注 PDF 的独立输入位于 [samples/manual-fingering.musicxml](samples/manual-fingering.musicxml)，可独立运行 `MuseScore4.exe -o manual-fingering.pdf samples/manual-fingering.musicxml`。导出实测为 MuseScore Studio 4.7.8。
