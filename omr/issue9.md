# Issue #9 · 手别文字和短谱行

复现基线为 PR #8 的 `35940b8e55ed3b3ce111054b301b0ba15492aeea`。实测 Windows x64、Audiveris 5.11.0 控制台版、MuseScore Studio 4.7.8、Python 3.12，使用项目自编谱。公开证据只包含这两份自编谱的 MusicXML，归档已把来源路径改成输入文件名。 [手别复现](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/9#issuecomment-7482932888) · [漏行复现](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/9#issuecomment-7483001441)

| 输入 | 修复前 | 修复后 |
| --- | --- | --- |
| 手别，300 dpi | [无两条方向文字](fixtures/issue9/marked-before.musicxml) | [两次独立运行均恢复](fixtures/issue9/marked-after.musicxml)。上谱表 1 写 `L.H.`，下谱表 2 写 `R.H.`，均在第 1 小节第 1 拍，标记无独立声部。对应音符仍在声部 1、5。 |
| 双谱表 A4，210 dpi | [仅第 1–6 小节](fixtures/issue9/dual-210-before.musicxml) | [第 1–8 小节](fixtures/issue9/dual-210-after.musicxml)，74 个事件与参考谱一致。 |
| 双谱表 A4，300 dpi | [仅第 1–6 小节](fixtures/issue9/dual-300-before.musicxml) | [第 1–8 小节](fixtures/issue9/dual-300-after.musicxml)，74 个事件与参考谱一致。 |

两种 DPI 的第 7 小节都在第二谱行。上谱 C5 和下谱 C3 的 `tie/tied=start` 均在第 6 小节第 2 拍，`tie/tied=stop` 均在第 7 小节第 1 拍。参考谱下方音符声部 2 在 Audiveris 输出中编号为 5，事件的谱表和起拍正确。

把恢复标记的识别谱交给基线集成服务生成双手指法。原版和初学者版在第 2–5 小节均通过写回校验，上谱左手 12 个新起音、下谱右手 4 个。把上方标记移到第 2 小节后重新渲染并识谱，入口返回 `HAND_TEXT_UNCERTAIN`。常规自制谱在未安装英语模型时仍通过谱行检查，右手四小节验收通过，手别返回 `ocr_model_missing`。

## 定位与修复范围

- **文字识别**。原版启用 `eng` 可导出标题。内部 `.omr` 的文字对象只有标题和乐器名，降低默认文字置信度的对照也未导出手别。因而最迟在保存识别结果时就已缺失文字。本修复使用独立的 Tesseract 谱表上方带状区域 OCR，缩写须符合格式与置信度阈值。
- **谱表与位置**。使用 Audiveris 的谱线坐标切分 OCR 区域，以该谱表的首个零偏移音头校验横向对齐。当前可写回单钢琴分谱、上下双谱表、全曲开头的明确 `L.H.` 或 `R.H.`。在其他位置发现缩写、低置信候选、同一谱表多个候选或无法对齐时，返回待复核错误。
- **MusicXML**。在第一小节的时间游标为零处写入谱表级 `direction/words` 和 `staff`。保留原有音符和声部编号，集成分支现有手别解析可直接读出左手谱表 1、右手谱表 2。
- **漏行**。原版 `GRID` 先找到四组五线，随后短谱表宽度未达到 `LinesRetriever.minStaffLength=30` 个谱线间距，只剩首行。独立检测原图五条等距长线并与 `.omr` 谱表坐标匹配。发现未覆盖谱表时，用阈值 18 对整页重跑一次。保留同一识谱任务中的跨行延音连接。复跑仍缺谱或无法确认覆盖时，拒绝发布 MusicXML。 [GRID 文档](https://audiveris.github.io/audiveris/_pages/explanation/steps/grid/) · [固定版本谱线筛选源码](https://github.com/Audiveris/audiveris/blob/5.11.0/app/src/main/java/org/audiveris/omr/sheet/grid/LinesRetriever.java)

## Agent C 接入

沿用 `omr.recognize.recognize(image, output_dir, executable, timeout)`。服务的 Python 环境新增 `omr/requirements.txt`。英语手别 OCR 使用 `TESSDATA_PREFIX` 中的 `eng.traineddata`，未设时查 Windows Audiveris 默认配置。首次和重跑分别应用调用超时。

| 字段或错误 | 触发与处理 |
| --- | --- |
| `page_coverage.status = matched` | 符合几何假设的原图谱表与识谱谱表逐组匹配，导出谱行数一致。可用 `image_staves`、`audiveris_staves`、`musicxml_systems` 和 `musicxml_measures_per_system` 诊断。短谱重跑见 `short_staff_retry` 和 `before_retry`。 |
| `page_coverage.status = unconfirmed` | 斜拍、曲谱变形、折断谱线、多分谱等使独立检查无法覆盖。按待确认处理，页面不可据此显示谱面完整。 |
| `STAFF_COVERAGE_MISMATCH` | 检出原图有未匹配的谱表，重跑仍无法确认，或导出谱行数不一致。失败时无 `musicxml_path`，有 `page_coverage` 和 `log_path`，重跑引擎失败另有 `retry_code`。 |
| `hand_text.status = recovered` | `markers[]` 给出 `text`、`part_id`、`staff`、`voice`、`measure_index`、`measure_number`、`beat`、`quarter_offset`、`source`。以写回 XML 的方向标记作为指法路由依据。每条记录仅确认已定位的标记。 |
| `hand_text.status = unconfirmed` | `reason` 区分无可读开头标记、缺英语模型或依赖、OCR 失败、原生缩写需复核、布局不支持等。若场景需要确认手别，需用明确的路线或人工核对谱，不能用默认上右下左得出「核对成功」。 |
| `HAND_TEXT_UNCERTAIN` | 发现类似手别的文字但不能安全定位。返回 `hand_text.candidate` 中的谱行序号、谱表和横坐标供诊断，无 `musicxml_path`。 |
| `IMAGE_CHECK_UNAVAILABLE` / `OMR_GEOMETRY_UNAVAILABLE` | 缺 Pillow 或 Audiveris 未留下可解析谱表几何。按识谱运行失败处理。 |

几何检测目前覆盖清晰近水平的五线谱。小于检测长度的谱行、严重断线、小节内部漏音或同一谱行丢小节仍可能漏检。OCR 未读到字样时无法区分「无标记」和「漏识」，其他缩写、下置文字、手写、声部级标记及中途换手没有自动确认。该分支交付识谱入口和证据，HTTP 状态与页面下载门禁由 Agent C 接入。

## 复现命令

在工作树根目录运行，先将 `$omrExe`、`$museExe` 指向固定版本程序，并确保 `pdftoppm` 与 `pdfinfo` 可用。使用安装了项目依赖的 Python。

```powershell
python -m pip install -r omr/requirements.txt
$omrRun = Join-Path ([IO.Path]::GetTempPath()) ('piano-issue9-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path "$omrRun/tessdata" -Force | Out-Null
$omrData = "$omrRun/tessdata/eng.traineddata"
curl.exe -fsSL -o $omrData https://raw.githubusercontent.com/tesseract-ocr/tessdata/4.1.0/eng.traineddata
if ($LASTEXITCODE -or (Get-FileHash -LiteralPath $omrData).Hash -ne
    'DAA0C97D651C19FBA3B25E81317CD697E9908C8208090C94C3905381C23FC047') { throw 'Invalid OCR model' }
$env:TESSDATA_PREFIX = Join-Path $omrRun 'tessdata'
$marked = (Resolve-Path 'omr/fixtures/issue9/marked-reference.musicxml').Path
$dual = (Resolve-Path 'baseline/issue10/dual-staff-input.musicxml').Path
$style = (Resolve-Path 'print-a4.mss').Path
$argsMarked = "-o `"$omrRun/marked.pdf`" `"$marked`""
$argsDual = "-o `"$omrRun/dual.pdf`" -S `"$style`" `"$dual`""
foreach ($command in $argsMarked, $argsDual) {
    $job = Start-Process -FilePath $museExe -ArgumentList $command -WindowStyle Hidden -Wait -PassThru
    if ($job.ExitCode) { throw 'MuseScore export failed' }
}
pdfinfo "$omrRun/dual.pdf"
pdftoppm -r 300 -png -singlefile "$omrRun/marked.pdf" "$omrRun/marked-300"
foreach ($dpi in 210,300) { pdftoppm -r $dpi -png -singlefile "$omrRun/dual.pdf" "$omrRun/dual-$dpi" }

foreach ($name in 'marked-300','dual-210','dual-300') {
    $image = "$omrRun/$name.png"
    $before = "$omrRun/before-$name"
    & $omrExe -batch -transcribe -export -constant org.audiveris.omr.sheet.BookManager.useCompression=false -output $before -- $image
    if ($LASTEXITCODE) { throw "Baseline failed for $name" }
    $json = python -m omr.recognize $image --output-dir "$omrRun/after-$name" --audiveris $omrExe
    if ($LASTEXITCODE) { throw $json }
    $run = $json | ConvertFrom-Json
    $label = if ($name -eq 'marked-300') { 'marked' } else { $name }
    Copy-Item -LiteralPath "$before/$name.xml" -Destination "$omrRun/$label-before.musicxml"
    Copy-Item -LiteralPath $run.musicxml_path -Destination "$omrRun/$label-after.musicxml"
}
python -m omr.verify_issue9 $omrRun
```

若本机 Java 堆预留失败，实测可在运行识谱前用进程变量 `$env:_JAVA_OPTIONS='-Xms64m -Xmx512m -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1 -XX:+UseSerialGC'` 约束测试进程。公开提交前应清理 MusicXML 的 `source` 和 `source-file` 本机路径，排除 OCR 模型、机器配置和运行日志。
