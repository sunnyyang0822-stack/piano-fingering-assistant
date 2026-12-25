# Issue #10 · 右手、左手和双手指法

算法沿用未改动的 PianoPlayer 3.0.2，固定提交 `6fb0e2114d7b21f75c0be5208172e1243a57323e`，环境及 MIT 许可证见[首轮基线](../original.md)。逐音验收复用 #9 的谱面定位与写回检查。[任务 #10](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/10) · [逐音核验 #9](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/9)

## 接入

- `--hand right|left|both`，默认 `right`。两种算法由 `--mode original|beginner` 选择。
- 单手传 `--part --staff --voice`。part 从 0 起，staff 从 1 起。右手旧命令和 JSON 兼容。左手也可明确选择单谱表的 staff 1。
- 双手传 `--right-part --right-staff --right-voice --left-part --left-staff --left-voice`。两条路线须不同，目标为连续 4–8 个实际存在的整数小节，两条路线各选一条单声部。两手使用相同的 `--start --end`，传谱面编号，含首尾。若仅给一手配置、两路线相同、选段超范围，或任一手生成与核对失败，退出 1。两手都成功才替换输出文件。调用方据退出码判断本次结果。
- 指法计划与技法报告分别由 `--annotation-plan`、`--report` 写到本机。双手 JSON 在 `hands.right`、`hands.left` 下分别给出 part、staff、voice 和逐音结果。单手保留旧平铺结构，左手另有 `hand: "left"`。失败返回 stderr JSON `error`，用于本机诊断。C 可将失败显示为简短状态。
- 模块在序列化后校验。C 可额外调用 `fingering.verification.verify_manifest(source_root, output_root, manifest)`，先确认 manifest 的手别、两手路线、范围和模式与请求一致。旧接口 `verify_writeback` 仍接受单手及小节序号。计划位置为 part、staff、voice、小节序号、小节编号、精确拍点、同位置出现次数。用户原谱和逐音报告留在本机。

## 复现

从项目根目录用 PowerShell 执行。先按[依赖说明](../original.md)设置 `$ppPython`。

```powershell
$score = 'baseline/issue10/dual-staff-input.musicxml'
$run = Join-Path ([IO.Path]::GetTempPath()) ('piano-issue10-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run | Out-Null
$routes = @{
    right = @('--part','0','--staff','1','--voice','1')
    left  = @('--part','0','--staff','2','--voice','2')
    both  = @('--right-part','0','--right-staff','1','--right-voice','1',
              '--left-part','0','--left-staff','2','--left-voice','2')
}
foreach ($hand in 'right','left','both') {
    foreach ($mode in 'original','beginner') {
        $route = $routes[$hand]
        & $ppPython -m fingering $score --hand $hand @route --start 2 --end 7 --mode $mode --output "$run/$hand-$mode.musicxml" --report "$run/$hand-$mode-report.json" --annotation-plan "$run/$hand-$mode-plan.json"
        if ($LASTEXITCODE) { throw '指法生成或核对失败' }
    }
}
& $ppPython -c 'from pianoplayer.cli import main; raise SystemExit(main())' $score -l --manual-routing -lpart 0 --lstaff 2 -rpart 0 --rstaff 1 -s 2 -n 6 -d 0 --hand-size M --chord-note-stagger-s 0.05 -z -o "$run/left-upstream.musicxml"
Get-FileHash "$run/left-upstream.musicxml", "$run/left-original.musicxml"
& $ppPython -m unittest fingering.test_fingering fingering.test_hands -v
```

## 实测

[自编双谱表测试谱](dual-staff-input.musicxml)共 8 小节。第 2–7 小节为目标，第 1、8 小节用于检查范围。逐小节检查了双谱表事件。两手各有 29 个目标新起音、5 个休止和一处跨小节延音。第 6 小节两手分别重奏两个独立的 C5、D3，然后从 C5、C3 开始延音。第 7 小节两手均先延音续接，接着八分休止，再各自重新起音。29 个目标起点为两手同拍，逐音核验按手别路线分别归属。

| 检查 | 结果 |
| --- | --- |
| 左手上游原版对照 | 封装与上游 CLI 逐字节相同。共同 SHA-256 为 `93af02bd043e03762ec377c48fbea4135133408b21289e346fdda024c71f54c6`。 |
| 原版与初学者写回 | 四个单手输出均为 29/29，两个双手输出均为 58/58。仅给各路线的目标新起音写指法，休止、续音和第 1、8 小节未加标。 |
| 谱面及防错 | 所有输入和输出通过 MusicXML 4.0 XSD。验证器逐音检查原始事件、写回数字及穿指标记。交换两手同拍的两个不同有效数字、在延音续接加标，都判失败。模拟第二手写错也拒绝发布，已有输出和报告保留。 |
| 右手回归 | 既有冒烟谱和换位练习谱的两版输出逐字节匹配，原有逐音对照通过。 |
| 单谱表左手 | 明确传 `--hand left --staff 1`，用既有练习谱实测，两种模式均标 25 个目标起音。 |

## 初学者手别验证

维持两个白键间距的换位阈值、相邻换位一拍以内的连续换位阈值，以及至少十六分音符长的休止门槛。沿用 PianoPlayer 的左手镜像坐标构建动作代价。跨小节连音按实际释放时点判断休止。右手上行拇指穿过、下行其他手指跨过拇指。左手下行拇指穿过、上行其他手指跨过拇指。

| 手别 | 换位 | 连续换位 | 休止换位 | 穿指 |
| --- | ---: | ---: | ---: | ---: |
| 右手（原版 → 初学者） | 5 → 3 | 3 → 0 | 2 → 1 | 3 → 2 |
| 左手（原版 → 初学者） | 5 → 3 | 3 → 0 | 2 → 1 | 3 → 2 |

初学者版两手都利用第 3–4 小节之间的八分休止换位，右手落 A5，左手落 E2。保留的穿指如下。

| 小节和新起音序号 | 右手 | 左手 |
| --- | --- | --- |
| 第 3 小节第 2 音 | B4 → C5 上行，5 → 1 拇指穿过 | D3 → C3 下行，5 → 1 拇指穿过 |
| 第 4 小节第 8 音 | F5 → E5 下行，1 → 4 跨拇指 | G2 → A2 上行，1 → 4 跨拇指 |

测试谱由已有练习谱改编，验收结论仅覆盖指定样例，实际演奏体验不在本期范围内。C 负责前端三种手别与两种算法的组合、页面状态、PDF 和 MusicXML 下载的逐音对照。

## 可恢复的生成失败

PianoPlayer 自动深度若漏出目标指法，模块以同一手别和选段，使用干净音符副本按固定深度 9 重算一次。成功回复以 recovered_original_depth 按手记录这次重算。本机对照报告对应手别的 original_depth 为 9。原版所用算法仍为固定版本的 PianoPlayer。两次均不完整时，失败信息包含手别、小节和 MIDI 音高。

写回只改手指号和应用自己的穿指标记，保留原谱已有的记谱容器。回归覆盖左手音符已有隐藏记谱容器时的双手成功写回，也模拟左手第一次漏指法、第二次成功。修正和重算之后均须通过同一份逐音核验。两手六种组合的历史样例输出逐字节相同。
