# 面向钢琴初学者的拍谱与自动指法标注工具

在本机上传单页 PNG/JPG 乐谱。在四步界面中识谱、选择连续 4–8 小节、预览一行带指法的谱面，再下载本次确认的 MusicXML 和 PDF。支持仅右手、仅左手和双手，以及原版和初学者版。两种文件均保留完整乐谱。

## Windows 启动

安装原生 Python 3.12 x64、Git 和 Audiveris 5.11.0 Windows Console 版。MuseScore Studio 4 可用于独立查看 MusicXML，并为旧导出接口提供支持。PianoPlayer 使用团队验证的上游提交。项目内可使用以下 PowerShell 命令安装到虚拟环境。

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

执行 `powershell.exe -NoProfile -File .\launch.ps1`，会打开 Edge 应用窗口，默认连接 `http://127.0.0.1:8765/`。若该端口仍运行缺少自动手别分配的四步版服务，启动器会保留旧服务并改用 8766。桌面快捷方式可使用同一启动命令和项目工作目录。加上 `-NoBrowser` 可只启动服务并输出网址。在机器上的安装路径与默认路径不同时，把以下内容保存在工作树根目录的 `launch.local.psd1`，填写实际路径。

```powershell
@{
    PYTHON_EXE      = 'C:\path\to\python.exe'
    AUDIVERIS_EXE   = 'C:\path\to\Audiveris.exe'
    MUSESCORE_EXE   = 'C:\path\to\MuseScore4.exe'
    TESSDATA_PREFIX = 'C:\path\to\tessdata'
}
```

如指定 `PYTHON_EXE`，请选择已安装项目依赖的环境。手别识别所需的英语模型 `eng.traineddata` 放入 `TESSDATA_PREFIX`。安装及复验方法见[手别与漏行说明](omr/issue9.md)。如果本机 Java 可用内存不足，可在本机配置内设置 `_JAVA_OPTIONS = '-Xms32m -Xmx320m -XX:+UseSerialGC -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1'`。修改配置后，关闭原有服务进程并重新启动。日志位于 `%LOCALAPPDATA%\PianoFingeringAssistant`。本机图像识别和转换使用临时目录，请求结束后清理。为支持步骤返回，同一服务内最近生成的结果保留在内存中。

## 调用约定

- **A · 识谱**：使用 [`omr/recognize.py`](omr/README.md) 识别单页 PNG/JPG。页面显示导出 XML 的实际小节编号，选段以 part 内从 1 开始的文档顺序表示。
- **B · 指法**：选段位置映射为实际小节号。用 [`python -m fingering`](baseline/issue10/README.md) 传入源 MusicXML、各手的 part、staff、voice、起止小节和版本。双手共用小节范围。两手均逐音核验成功后，页面提供一份含两手指法的 MusicXML 和相应 PDF。
- 手别以选段中生效的 `L.H.`、`R.H.` 等明确标记为准。普通双谱表上方为高音谱号、下方为低音谱号时，默认右手弹上方、左手弹下方。单谱表只有一条旋律时，自动匹配所选单手。仅在仍有多条可用旋律时显示选择器。双手须各有一条不同的旋律。
- 页面「核对成功」表示后台逐音核对了算法指法和 MusicXML 写回。截图识别完成时显示「识谱完成」。截图和识谱是否一致须有独立参考才能验证。
- **预览与下载**：Verovio 对已核验的完整 MusicXML 排版。预览显示第一条包含本次新增指法的完整谱行，双谱表一起显示。PDF 和 MusicXML 在同一次生成中备妥，由确认后的结果提供下载。

## 验收样例

上传 [反转手别自编截图](docs/acceptance/marked-input.png)，选择第 2–5 小节，依次试用仅右手、仅左手和双手的原版及初学者版。右手应对应下谱表 2、声部 5，左手应对应上谱表 1、声部 1。确认后下载 PDF 与 MusicXML，参照 [自编参考谱](omr/fixtures/issue9/marked-reference.musicxml) 和[手别验收](docs/acceptance/hand-routing.md)逐音核对。其他样例见[桌面验收](docs/acceptance/hands.md)和[双手差异样例](baseline/issue10/README.md)。
