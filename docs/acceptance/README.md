# 桌面验收与样例

> 本页保留当时版本的验收记录。当前桌面操作请看[演示与验收清单](handover.md)。

## 复验步骤

1. 按[启动说明](../../README.md)配置环境。Windows 桌面快捷方式指向本机的 `launch.ps1`。
2. 在应用上传 [A 的单页截图](../../omr/fixtures/score.png)，点击「开始识谱」。核对谱表 1、声部 1，选第 2–5 小节。
3. 点击「生成指法」。下载 PDF 和 MusicXML。切换「初学者指法」，等结果更新，再下载两种格式。用 PDF 查看器打开 PDF，用 MuseScore 打开 MusicXML。
4. 上传[差异样例截图](practice-upload.png)，识谱后选择第 1–4 小节，生成并切换原版和初学者指法。在初学者结果的逐小节清单查看第 2 小节 C5「拇指穿过」和第 3 小节 E5「其他手指跨过拇指」。

## 核对结果

- 主样例两版各标注 12 个起音。第 2 小节两个 B4 各标 2，两处四分休止保留。第 3–4 小节的 B4 延音线保留，续接音无新增指法。
- 两版 PDF 均为 A4 单页，数字位于对应音符上方。两份 MusicXML 均由 MuseScore 重新导入；每版上传给排版服务的字节与其 MusicXML 下载逐字节相同。
- 差异样例显示两版各自的结果。初学者结果逐小节清单可找到两类穿指提醒。
- 首版范围为单页印刷谱、右手单声部、连续 4–8 小节。此处保留首版样例记录，当前验收范围见[演示与验收清单](handover.md)。

**界面**。[原版与双下载](original-interface.png) · [初学者与双下载](beginner-interface.png) · [穿指提示](crossing-interface.png)

**PDF 与源文件**。[原版参考 PDF](reference-original.pdf) · [对应可编辑 MusicXML](../../baseline/omr-reference-original.musicxml)

原版参考 PDF 由 MuseScore Studio 4.7.8 从同一 MusicXML 导出。使用 `MuseScore4.exe -o score.mscz score.musicxml`，再运行 `MuseScore4.exe -S print-a4.mss -o score.pdf score.mscz`。

## 样例来源

仓库所收谱例为项目自编练习，截图与 PDF 由这些练习生成。差异样例使用 [B 的练习谱](../../baseline/practice-input.xml)，由 MuseScore 排版并栅格化。识谱样例来源及 Leipzig 字形授权见 [识谱说明](../../omr/README.md)。PianoPlayer 通过固定提交安装，保留 [MIT 许可证](../../fingering/LICENSE-PianoPlayer)。仓库中的 PDF、位图与界面截图均来自这些项目样例。
