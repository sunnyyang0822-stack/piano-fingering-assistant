# 面向钢琴初学者的拍谱与自动指法标注工具

上传一张清晰、正向的单页钢琴谱截图，选择连续 4–8 小节，为右手、左手或双手生成初学者指法。每只手在选段内限一条单声部旋律。可下载整页 PDF 和可编辑的 MusicXML，只有所选范围和手别会新增指法。

**快速演示**　下载[项目自编截图](omr/fixtures/score.png)，选择第 2–5 小节、仅右手、标准手型。完整操作和预期结果见[演示与验收清单](docs/acceptance/handover.md)。

## 从首页到下载

1. 点击「开始标注」，上传 PNG 或 JPG，点击「开始识谱」。页面只提示识谱状态，不展示上传图片或逐音明细。
2. 识谱完成后选起止小节、手别和手型，点击「生成指法」。明确的 `L.H.` 和 `R.H.` 优先。普通上下高低音双谱表默认右上左下，单谱表唯一旋律自动匹配所选单手。只有存在歧义时才需要选择旋律。双手须各有一条不同的旋律。
3. 预览第一行含新增指法的谱面。有其他可用方案时，可用「换一套指法」比较，再点「确认指法」。页面统一使用初学者规则，原版保留作实验对照。
4. 确认后应用会尝试保存到这台电脑的「我的曲谱」。下载 PDF 或 MusicXML 后仍可下载另一种格式。点击右下角「回到首页」，完成的任务会结束，首页恢复「开始标注」。未完成的任务可在当前会话继续。

「指法标注已核对」表示程序已把算法计划与 MusicXML 中各音符的实际指法逐一比对。识谱准确性依据独立参考谱复核。本期验收覆盖识谱、指法规则和软件流程，未评估实际演奏体验。

## Windows 启动

安装原生 Python 3.12 x64、Git 和 Audiveris 5.11.0 Windows Console 版。MuseScore Studio 4 可用于独立查看 MusicXML，并为旧导出接口提供支持。PianoPlayer 使用团队验证的上游提交。项目内可使用以下 PowerShell 命令安装到虚拟环境。

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

在仓库根目录执行 `powershell.exe -NoProfile -File .\launch.ps1` 打开 Edge 应用窗口。启动器在本机 8765–8775 端口范围内寻找兼容服务或可用端口。加上 `-NoBrowser` 可只启动服务并输出网址。安装路径不同于默认值时，把以下内容保存在本机仓库根目录的 `launch.local.psd1`，填写实际路径。

```powershell
@{
    PYTHON_EXE      = 'C:\path\to\python.exe'
    AUDIVERIS_EXE   = 'C:\path\to\Audiveris.exe'
    MUSESCORE_EXE   = 'C:\path\to\MuseScore4.exe'
    TESSDATA_PREFIX = 'C:\path\to\tessdata'
}
```

如指定 `PYTHON_EXE`，请选择已安装项目依赖的环境。手别识别所需的英语模型 `eng.traineddata` 放入 `TESSDATA_PREFIX`。安装及复验方法见[手别与漏行说明](omr/issue9.md)。如果本机 Java 可用内存不足，可在本机配置内设置 `_JAVA_OPTIONS = '-Xms32m -Xmx320m -XX:+UseSerialGC -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1'`。修改配置后，关闭原有服务进程并重新启动。日志位于 `%LOCALAPPDATA%\PianoFingeringAssistant`。本机图像识别和转换使用临时目录，请求结束后清理。为支持步骤返回，同一服务内最近生成的结果保留在内存中。

已保存的曲谱独立存放在 `%LOCALAPPDATA%\PianoFingeringAssistant\library.sqlite3`，可重启后从「我的」下载。请勿提交个人谱面、数据库、日志或本机配置。若模型目录包含中文且识谱初始化报错，可先试用全英文目录，见 [#20](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/20)。

## 开源组件与团队工作

| 组件与验证版本 | 项目中的用途 |
| --- | --- |
| [Audiveris 5.11.0](https://github.com/Audiveris/audiveris) | 将截图转为 MusicXML。团队另做[手别文字复核与漏行检查](omr/issue9.md)。 |
| [PianoPlayer 3.0.2](https://github.com/marcomusy/pianoplayer/tree/6fb0e2114d7b21f75c0be5208172e1243a57323e) | 固定上游提交，保留[原版基线](baseline/original.md)和 [MIT 许可证](fingering/LICENSE-PianoPlayer)，复用键盘位置、手型和动作代价。 |
| [MuseScore Studio 4.7.8](https://github.com/musescore/MuseScore) | 导出早期参考 PDF，制作测试截图，独立打开可编辑的 MusicXML 复核。 |
| [Verovio 6.4.1](https://github.com/rism-digital/verovio) 与 [PyMuPDF 2.0](https://github.com/pymupdf/PyMuPDF) | 当前桌面版从已核对的同一份 MusicXML [排版预览并生成 PDF](score_engraving.py)。 |

团队在指法搜索中增加了对短时间连续换位的惩罚，优先利用休止换位，标记关键穿指位置，并结合手型和后续旋律调整短句五指手位。相关依据见[双手算法与调用方法](baseline/issue10/README.md)、[短句手位](docs/acceptance/five-position.md)和[候选指法](docs/acceptance/fingering-strategies.md)。团队还实现了手别分配、逐音写回核对、四步界面和本机曲谱库。
