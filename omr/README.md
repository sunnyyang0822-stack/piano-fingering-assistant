# 截图识谱首轮验证与集成交接

截至 2026-12-06，团队正式截图和人工核对谱尚未出现在本地项目或任务 #1 中。本轮使用自编的 6 小节钢琴双谱表，白底、正向、单页，截图 2278 × 1256。目标是右手第 2–5 小节，含同音重复、两处四分休止和一条跨小节延音。第 1、6 小节保留作上下文。谱面只使用 4/4、全音符、二分音符和四分音符。 [任务 #1](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/1)

- [输入截图](fixtures/score.png)
- [人工核对 MusicXML](fixtures/reference.musicxml)
- [实际 Audiveris 输出](fixtures/recognized.musicxml)。归档副本仅将 `identification/source` 和 `source-file` 中的本机路径改为 `score.png`，其余 XML 内容与实跑输出一致。
- [识谱入口](recognize.py) · [逐小节校验脚本](verify_fixture.py) · [样例渲染脚本](render_fixture.py)

## 逐小节核对

人工读截图，再将 Audiveris 导出的右手事件与人工核对谱逐小节比较。每项按四分音符拍数核对事件起拍、时值和所在小节，同时检查发声用的 `tie` 与记谱用的 `notations/tied`。两个独立白底运行的四个目标小节均通过，原始 MusicXML 的 SHA-256 一致。另用相同谱面的 JPEG 实跑，目标小节也全部通过。

| 小节 | 截图与导出中一致的右手事件（括号内为拍数） | 休止、延音线及边界 |
| --- | --- | --- |
| 2 | B4(1)、B4(1)、休止(1)、C5(1) | 第 1、2 拍为两个独立起音，第 3 拍休止，合计 4 拍。 |
| 3 | D5(1)、C5(1)、B4(2) | 第 3 拍 B4 开始延音，导出含 `tie=start` 和 `tied=start`，合计 4 拍。 |
| 4 | B4(1)、A4(1)、休止(1)、B4(1) | 第 1 拍 B4 接续上一小节，导出含 `tie=stop` 和 `tied=stop`。第 3 拍休止，第 4 拍 B4 重新起音，合计 4 拍。 |
| 5 | C5(1)、B4(1)、A4(1)、G4(1) | 换行后起始小节正确，合计 4 拍。 |

整页小节顺序为 1、2、3、4、5、6，前后上下文和第 6 小节终止线均保留。目标范围共 15 个事件，其中 13 个音符和 2 个休止。13 个音符中有 1 个延音续接，因此只有 12 个新起音。Audiveris 将左手声部从参考谱的 `voice=2` 重新编号为 `voice=5`，谱表仍为 `staff=2`。4/4 和两个谱表的谱号保留，参考谱显式的零升降号调号在识别输出中省略，等效于无升降号。

## 复现命令

固定 Audiveris **5.11.0**，提交 `9e1e55cd2746037d059345881c53e6a6754bffbd`。实测 Windows x64、OpenJDK 25.0.3、Tesseract 5.5.2、Python 3.12.12。使用上游 Windows 控制台发行包及其自带 Java，批处理无须另装 Java。运行当前入口前执行 `python -m pip install -r omr/requirements.txt`。手别文字 OCR 的英语数据、覆盖检查及新增返回字段见 [Issue #9 验收与集成交接](issue9.md)。首轮未配置 `eng` 时，正常乐谱仍可导出。 [发行包与校验值](https://github.com/Audiveris/audiveris/releases/expanded_assets/5.11.0) · [Audiveris CLI](https://audiveris.github.io/audiveris/_pages/guides/advanced/cli/) · [MusicXML 导出配置](https://audiveris.github.io/audiveris/_pages/reference/outputs/mxl/)

在工作树根目录用 PowerShell 执行。已有同版本控制台程序时，可直接将 `$omrExe` 指向它。

```powershell
$omrWork = Join-Path ([IO.Path]::GetTempPath()) ('piano-omr-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $omrWork | Out-Null
$omrMsi = Join-Path $omrWork 'Audiveris-5.11.0-windowsConsole-x86_64.msi'
$omrUrl = 'https://github.com/Audiveris/audiveris/releases/download/5.11.0/Audiveris-5.11.0-windowsConsole-x86_64.msi'
curl.exe -fsSL -o $omrMsi $omrUrl
if ($LASTEXITCODE -ne 0) { throw 'Audiveris download failed' }
if ((Get-FileHash -LiteralPath $omrMsi -Algorithm SHA256).Hash -ne
    '5f1b4e96a12c53c7da426814b76e599363c4181e291855996e0a6878dda95f71') {
    throw 'Audiveris SHA-256 mismatch'
}
$omrExtract = Join-Path $omrWork 'extracted'
$omrMsiArgs = "/a `"$omrMsi`" TARGETDIR=`"$omrExtract`" /qn"
$omrMsiRun = Start-Process msiexec.exe -ArgumentList $omrMsiArgs -WindowStyle Hidden -Wait -PassThru
if ($omrMsiRun.ExitCode -ne 0) { throw "Extraction failed ($($omrMsiRun.ExitCode))" }
$omrExe = Join-Path $omrExtract 'Audiveris/Audiveris.exe'
$omrOutput = Join-Path $omrWork 'result'
$omrJson = python omr/recognize.py omr/fixtures/score.png --output-dir $omrOutput --audiveris $omrExe
$omrExit = $LASTEXITCODE
$omrRun = $omrJson | ConvertFrom-Json
if ($omrExit -ne 0) { throw $omrJson }
python omr/verify_fixture.py omr/fixtures/reference.musicxml $omrRun.musicxml_path
```

也可直接调用上游，与入口使用的批处理选项一致。

```powershell
$omrInput = (Resolve-Path 'omr/fixtures/score.png').Path
$omrNative = Join-Path $omrWork 'native'
& $omrExe -batch -transcribe -export `
    -constant 'org.audiveris.omr.sheet.BookManager.useCompression=false' `
    -constant 'org.audiveris.omr.sheet.BookManager.useOpus=false' `
    -output $omrNative -- $omrInput
if ($LASTEXITCODE -ne 0) { throw 'Audiveris failed' }
python omr/verify_fixture.py omr/fixtures/reference.musicxml (Join-Path $omrNative 'score.xml')
```

## 已知差异和首版范围

- **透明底 PNG 会导致整页失败。** 同一排版以透明背景输出，Audiveris 抛出 `No regularly spaced lines found`，影响第 1–6 小节整页。首跑和通过入口的复跑均失败，后者返回 `RECOGNITION_FAILED`，未生成 MusicXML。将截图合成到白底后，同一谱面的四个目标小节通过。首版建议将带透明通道的上传图先合成到白底，再交给识谱入口。
- **本样例的目标音乐符号未发现持续误判。** 首版建议先支持清晰正向的单页印刷谱，保留谱号、拍号和完整小节线，供用户在预览上复核片段。本轮证据覆盖一组同系统跨小节延音。跨系统延音、带升降号或附点的节奏、多声部、和弦、弱起、手写和手机斜拍留待更多样例验证。

透明底复现使用可选的排版依赖。识谱复现直接使用随仓库保存的 PNG。

```powershell
$omrRender = Join-Path $omrWork 'render-venv'
python -m venv $omrRender
$omrRenderPython = Join-Path $omrRender 'Scripts/python.exe'
& $omrRenderPython -m pip install 'verovio==6.4.1' 'resvg-py==0.2.6'
$omrTransparent = Join-Path $omrWork 'transparent.png'
& $omrRenderPython omr/render_fixture.py omr/fixtures/reference.musicxml $omrTransparent --transparent
$omrFailed = python omr/recognize.py $omrTransparent --output-dir $omrOutput --audiveris $omrExe |
    ConvertFrom-Json
$omrFailed
Select-String -LiteralPath $omrFailed.log_path -Pattern 'No regularly spaced lines found'
```

## Agent C 接入约定

当前前端是静态原型。起止小节控件在 `index.html`，谱面和结果来自 `prototype/app.js` 的固定数据。接入时由集成模块调用 `recognize.py`，也可以导入 `recognize(image, output_dir, executable, timeout=120)`。CLI 的标准输出为单行 JSON，退出码 0 表示生成可解析的有音高整页 MusicXML，退出码 1 表示处理失败。命令行参数拼写错误沿用 argparse 的退出码 2 和 stderr 用法说明。两次 Audiveris 调用各自应用超时。

| 字段 | 含义 |
| --- | --- |
| `ok`、`scope`、`audiveris_version` | 成功时为 `true`、`full_page`、`5.11.0`。 |
| `musicxml_path` | 绝对路径 `<output-dir>/omr-*/recognized.musicxml`，内容为未修改的上游整页 XML。每次调用使用独立任务目录。 |
| `log_path` | 任务目录内的 `audiveris.log`，收录版本与识谱详细日志。作为服务端诊断使用。 |
| `parts[].id`、`parts[].index` | MusicXML 的 part ID，以及给 PianoPlayer 使用的 0 基 part 索引。 |
| `measures[].index`、`measures[].number` | 各 part 中 1 基的文档顺序，以及 MusicXML 原始小节编号字符串。 |
| `measures[].staff_voices[]` | 每小节出现的谱表和声部，`staff` 为 1 基整数，`voice` 为 XML 字符串。缺省元素按 `1` 计。附音符与休止计数，延音续接计入音符。 |

首轮可传递 `{"part_index":0,"part_id":"P1","staff":1,"voice":"1","start_measure_index":2,"end_measure_index":5}`，起止小节均包含在范围内。先按导出的小节位置取片段，并用谱面预览确认首尾边界。再用这些位置对应的实际小节编号和目标谱表调用指法模块。本样例的第 2–5 个小节恰好是 `number="2"` 至 `number="5"`，对应 PianoPlayer 的 `-r --manual-routing -rpart 0 --rstaff 1 -s 2 -n 4`。若遇弱起、特殊编号或同谱表多个声部，先人工定位。PianoPlayer 当前按谱表筛选，同谱表的多声部需要另行处理。继续把完整 MusicXML 传给指法模块，以保留拍号、调号、小节上下文和完整的延音配对。延音续接使用 `tie type="stop"` 判断，续接音不新增指法。

失败返回 `{"ok":false,"code":"…","message":"…"}`，进入任务目录后失败还可返回 `log_path`，Audiveris 非零退出时提供 `engine_exit_code`。常见代码为 `INVALID_INPUT`、`ENGINE_NOT_FOUND`、`ENGINE_VERSION_FAILED`、`VERSION_MISMATCH`、`ENGINE_TIMEOUT`、`RECOGNITION_FAILED`、`NO_EXPORT`、`MULTIPLE_EXPORTS`、`INVALID_EXPORT`、`NO_NOTES`、`IO_ERROR`。即使成功导出也需复核音乐内容，尤其是目标范围两端和延音。若用户界面需要展示错误，使用 `code` 映射消息，本机路径和底层日志留在服务端。

## 样例来源与提交范围

练习旋律和伴奏为本任务自行编写，未使用教材、出版社谱面、上游示例或团队待确认的正式样例。白底位图由 Verovio 6.4.1（默认 Leipzig 乐谱字形，SIL OFL）和 resvg-py 0.2.6 渲染。归档包含自行编写的谱件、位图、去本机路径的 Audiveris 输出，以及复现所需脚本和说明。安装包、字库、环境目录、运行日志与本机配置均在仓库之外。 [Leipzig 字形授权](https://github.com/rism-digital/leipzig)
