# Agent C · 识谱与指法联调

识谱分支 `codex/audiveris-omr` 的提交 `5dcb15a1e710242329e85183b433f33e81cdbcf5` 提供人工核对的自编临时参考谱 `omr/fixtures/reference.musicxml` 和实际 Audiveris 导出 `omr/fixtures/recognized.musicxml`。两份谱均使用 part 0、staff 1、voice 1、第 2–5 小节（含两端）生成原版及初学者结果。[识谱交接](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/1)

- [参考谱的原版实际输出](omr-reference-original.musicxml)
- [参考谱的初学者实际输出](omr-reference-beginner.musicxml)
- [同一参考谱的逐音对照](omr-reference-comparison.json)

在指法工作树或已合并指法代码的项目根目录，用安装了 `fingering/requirements.txt` 的 Python 调用。用源谱小节编号传参。如果前端使用第几个小节定位，先映射到该 part 的 MusicXML `measure/@number`。

```powershell
python -m fingering INPUT.musicxml --part 0 --staff 1 --voice 1 --start 2 --end 5 --mode original --output OUTPUT.musicxml
python -m fingering INPUT.musicxml --part 0 --staff 1 --voice 1 --start 2 --end 5 --mode beginner --output OUTPUT.musicxml --report COMPARISON.json
```

成功时退出码 0，stdout 的 JSON 返回输出绝对路径、模式、路由、起止小节和起音数，指定 `--report` 时还返回报告路径。可预期失败时退出码 1，读取 stderr 的 JSON `error`，并以本次退出码判定现有输出能否使用。输出 XML 保持输入的完整谱，指法在 `notations/technical/fingering`。使用 `--report` 的 `crossing` 字段显示穿指提示，字段定位在后一个音。

| 小节 | 人工核对参考谱和识谱导出上的两版结果 |
| --- | --- |
| 2 | B4(2)、B4(2)、C5(3)。两个一拍 B4 各有指法，一拍休止保留。 |
| 3 | D5(4)、C5(3)、B4(2)。B4 保留两拍及延音起点。 |
| 4 | A4(1)、B4(3)。上一小节 B4 续接一拍并保留延音终点，一拍休止保留，第 4 拍 B4 重新起音。 |
| 5 | C5(4)、B4(3)、A4(2)、G4(1)。各一拍。 |

四次生成均标记 12/12 个目标新起音。音高、时值、小节、谱表、休止、重复音、发声延音及记谱延音均保留。两份输入及四份输出通过 MusicXML 4.0 XSD 校验，四份输出均可在 Verovio 6.4.1 导入并渲染 12 个指法。人工核对参考谱的上游原版与模块原版的 SHA-256 均为 `e30c4fe39991165a97e9096b89500c12860770f95fc2c5dea9fd010b88447a72`。该谱每小节的换位、连续换位、休止换位和穿指均为 0，两版输出相同。用于验证换位规则及穿指提示的对照见[自编练习谱](beginner.md)。
