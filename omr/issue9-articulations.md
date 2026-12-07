# Issue #9 · 手别文字误识为奏法

在 PR #8 基线 `56ee941a5ab25e010dbb0b81b3467b377d8be18c` 读取项目自编的 [marked-input.png](../docs/acceptance/marked-input.png)。参照 [marked-reference.musicxml](fixtures/issue9/marked-reference.musicxml)，第 1 小节、上方谱表 1、声部 1、第 1 拍的 B4 全音符不带奏法。基线识谱重复导出了 `strong-accent` 和 `staccato`。 [独立验收](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/9#issuecomment-7484016147)

## 定位和修复

固定 Windows Console Audiveris 5.11.0。停在 `CURVES` 保存的 `.omr` 中没有任何奏法对象。停在下一步 `SYMBOLS` 时，首个 B4 和弦（ID 547）已经链接到 `MARCATO`（字形范围 x=504、y=485、35×32）及 `STACCATO`（x=534、y=511、5×6）。两处都落在 `L.H.` 的 OCR 文字范围内。Audiveris 原生全量运行保留这两条内部关系，MusicXML 导出照常把关系序列化为 `strong-accent` 和 `staccato`。手别恢复和指法写回在其后运行。 [Audiveris 符号工厂](https://github.com/Audiveris/audiveris/blob/5.11.0/app/src/main/java/org/audiveris/omr/sheet/symbol/InterFactory.java) · [断奏候选](https://github.com/Audiveris/audiveris/blob/5.11.0/app/src/main/java/org/audiveris/omr/sheet/symbol/DotFactory.java) · [MusicXML 导出](https://github.com/Audiveris/audiveris/blob/5.11.0/app/src/main/java/org/audiveris/omr/score/PartwiseBuilder.java)

恢复开头手别时复用已确认的 OCR 框。只有在字形属于该谱表起拍和弦、形状对应上述两类、位于音符上方、字形框完整落在文字框内且 MusicXML 对应项唯一时，才移除这一条奏法。保留上下谱表的手别方向文字、音符和既有路由。没有新增依赖、状态码或接口字段。

## 实测结果

| 样例 | 结果 | MusicXML |
| --- | --- | --- |
| 原截图 | 两项误标均移除。两个手别标记仍分别是谱表 1 的 `L.H.`、谱表 2 的 `R.H.`，均在第 1 小节第 1 拍生效。删除两条误标后，修复前后的整个分谱树相同。 | [修复前](fixtures/issue9-articulations/marked-before.musicxml) · [修复后](fixtures/issue9-articulations/marked-after.musicxml) |
| 自编奏法对照 | 在同一个 B4 上方印刷真实的强重音与断奏，MuseScore 4.7.8 导出并以 300 dpi 渲染后，两项奏法与两条手别均保留。另在同一个 B4 下方印刷两项奏法，识别也通过。 | [上方奏法参考](fixtures/issue9-articulations/positive-reference.musicxml) · [上方奏法实测](fixtures/issue9-articulations/positive-after.musicxml) |
| 单页 A4 八小节谱，210 和 300 dpi | 都通过短谱行重试恢复第 7–8 小节，逐音核对各 74 个事件。两手的 C5／C3 延音从第 6 小节第 2 拍起，到第 7 小节第 1 拍续接。 | [八小节回归参考和检查方法](issue9.md) |

原图与上下方奏法对照均经集成服务的上传识谱函数重复通过。归档实际 MusicXML 只改写了本机来源路径字段。图片与谱面源于项目自编谱。

## 复现命令

在修复工作树根目录运行。将 `$Audiveris` 和 `$MuseScore` 指向对应控制台程序和 MuseScore，使用安装了项目依赖的 Python，并按 [现有验收说明](issue9.md#复现命令) 配置 `TESSDATA_PREFIX` 和 Poppler。

```powershell
$run = Join-Path ([IO.Path]::GetTempPath()) ('piano-articulation-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run | Out-Null
$src = (Resolve-Path 'docs/acceptance/marked-input.png').Path
$ref = (Resolve-Path 'omr/fixtures/issue9-articulations/positive-reference.musicxml').Path
$pdf = Join-Path $run 'positive.pdf'
$muse = Start-Process -FilePath $MuseScore -ArgumentList "-o `"$pdf`" `"$ref`"" -WindowStyle Hidden -Wait -PassThru
if ($muse.ExitCode) { throw 'MuseScore export failed' }
pdftoppm -r 300 -png -singlefile $pdf "$run/positive"
if ($LASTEXITCODE) { throw 'PNG render failed' }

# 原版 Audiveris 的中间项目，可解包查看 sheet#1/sheet#1.xml。
foreach ($step in 'CURVES','SYMBOLS') {
    & $Audiveris -batch -step $step -save -output "$run/$step" -- $src
    if ($LASTEXITCODE) { throw "$step probe failed" }
}

$afterJson = python -m omr.recognize $src --output-dir "$run/marked" --audiveris $Audiveris
if ($LASTEXITCODE) { throw $afterJson }
$positiveJson = python -m omr.recognize "$run/positive.png" --output-dir "$run/positive" --audiveris $Audiveris
if ($LASTEXITCODE) { throw $positiveJson }
$after = $afterJson | ConvertFrom-Json
$positive = $positiveJson | ConvertFrom-Json
python -m omr.verify_articulations omr/fixtures/issue9-articulations/marked-before.musicxml $after.musicxml_path $positive.musicxml_path
```

要重新生成修复前的证据，在 `56ee941a5ab25e010dbb0b81b3467b377d8be18c` 的独立工作树执行相同的 `python -m omr.recognize` 命令，其中 `$src` 指向同一张 PNG。八小节两种 DPI 可直接复用 [上一轮复现命令](issue9.md#复现命令)。

## 给 Agent C

可直接集成此分支的识谱提交，`ok`、`hand_text`、`page_coverage` 和错误码沿用基线。当前规则只处理已确认开头手别文字内、可以唯一归属的两种误标。手别文字未识别、文字与真实奏法黏连、同类型上方符号无法唯一对应，或其他文字和音乐符号之间的混淆仍需复核。

本次 300 dpi 八小节回归以受控 Java 内存参数通过。独立验收有一次 metaspace 提交失败、随后复跑成功的记录。此前 A 的 Windows 运行也留下了 `Chunk::new` 原生分配失败日志，启动参数显示 jpackage 的 `-Xmx8G` 在 `JAVA_TOOL_OPTIONS` 之后。若 C 能稳定复现，请保留失败运行的完整 `audiveris.log` 和 `hs_err_pid*.log`，同时记录是否发生在首次识谱或短谱行重试，以及进程最终 JVM 参数。以下为本地验证用的进程级配置，没有写入应用启动脚本。

```powershell
$env:_JAVA_OPTIONS = '-Xms64m -Xmx512m -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1 -XX:+UseSerialGC'
```
