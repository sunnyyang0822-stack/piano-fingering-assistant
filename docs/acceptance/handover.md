# 桌面演示与验收清单

本页以 [PR #18](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/pull/18) 合并时的桌面流程为准。下方的截图和谱例来自项目自编材料。两版指法的归档用于对照，当前界面只提供一套初学者规则。

## 演示前准备

按[启动说明](../../README.md)打开应用。将[普通双谱表截图](../../omr/fixtures/score.png)和[手别反转截图](marked-input.png)保存为 PNG。演示时用测试环境或自编谱，避免展示个人历史曲谱。

| 操作 | 验收时看什么 |
| --- | --- |
| 从首页上传普通谱，开始识谱，选第 2–5 小节、仅右手、标准手型 | 识谱后可设置范围，无需逐音确认。普通谱自动选上方旋律。 |
| 生成指法，查看第一行 | 右手选段共 12 个新起音。第 2 小节重复音分别标注，两个休止和第 4 小节的延音续接无新增指法。下方左手无新增指法。整段以下载件复核。 |
| 如果出现「换一套指法」，切换后确认最终方案 | 只保存确认的结果。不同方案若指法相同会合并，无需为演示强行切换。 |
| 分别下载 PDF、MusicXML，再点「回到首页」 | 文件保留完整六小节，第 1、6 小节无新增指法。两份文件与确认的方案相符。确认写入并关闭文件后显示「下载完成」，首页恢复「开始标注」。 |
| 进入「我的」查看刚才保存的曲谱 | 可重新下载已保存的结果。曲谱入库和文件下载各有独立状态。入库失败时仍可下载并重试保存。 |
| 新开一次标注，上传手别反转谱，选择第 2–5 小节、仅左手 | 显式标记优先，左手应只标上谱表。改为仅右手应只标下谱表。对照[人工参考](../../omr/fixtures/issue9/marked-reference.musicxml)检查。 |

浏览器接管下载时，页面只能确认「已发起下载」，请在浏览器下载列表检查。取消或写入失败不能算作该格式已下载。需要离线展示文件结构时，可打开历史[原版参考 PDF](reference-original.pdf)和[对应 MusicXML](../../baseline/omr-reference-original.musicxml)，其中的指法数字可能与当前推荐结果不同。

## 证据索引

以下内容汇总各阶段已有记录，记录中的版本、测试环境和样例范围分别适用。

| 任务 | 证据与范围 |
| --- | --- |
| [#1 识谱](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/1) | [人工参考](../../omr/fixtures/reference.musicxml)与 [Audiveris 实际输出](../../omr/fixtures/recognized.musicxml)的右手第 2–5 小节共 15 个事件。[逐小节结果](../../omr/README.md)记录时值、拍点、延音、休止、小节边界及声部编号差异。PNG、JPEG 均通过。 |
| [#9 对应关系](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/9) | [两版逐音对照](../../baseline/omr-handoff.md)、[三种手别](hands.md)及[反转手别与短谱行](hand-routing.md)覆盖预览和下载。错误谱表、交换有效指法和延音续接加标均须拒绝，见[写回验证](../../baseline/issue10/README.md)。自编谱多出的两个奏法最早出现在 Audiveris 的符号识别阶段，[修复前后对照](../../omr/issue9-articulations.md)同时检查真实奏法未被误删。 |
| [#14 曲谱库与流程](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/14#issuecomment-8003236277) | 候选 `b45e059` 的桌面导航 3 项、隔离浏览器回放 10 组均通过。重启后 2 对下载文件逐字节一致，连续切换 6 次只保存最终选择。 |
| [#18 下载收尾](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/pull/18) | 候选 `da25113` 的[下载](../../prototype/test-download.cjs)、[排队](../../prototype/test-queue.cjs)和[工作流](../../prototype/test-workflow.cjs)均有通过记录。覆盖取消、重试、重复下载和返回首页。未实测物理磁盘耗尽。 |

## 算法对照与已知限制

- 使用[同一份双手自编谱](../../baseline/issue10/dual-staff-input.musicxml)的第 2–7 小节对比[原版 PDF](hands-original.pdf)和[初学者版 PDF](hands-beginner.pdf)。[标准手型下的对照结果](../../baseline/issue10/README.md)显示，每手换位由 5 次降至 3 次，连续换位由 3 次降至 0 次。结果限于该样例，不能用于推断实际演奏表现。
- [#6 真人试弹](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/6)已从本期验收范围移除。交付保留同源谱面对照、识谱复核和软件流程验收，早期记录中提及的试弹待办已取消。
- [#19 斜体缩写](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/19) 有自编样例因手别无法确认被拦截。[#20 中文模型目录](https://github.com/sunnyyang0822-stack/piano-fingering-assistant/issues/20) 有单机识别失败记录，可先用全英文路径。两项均待当前主线复验。
- 早期用户反馈的错位缺少同次输入、选段设置和输出文件，无法确定原曲原因。现有结论仅适用于已有样例。如再次出现，请在本机保留同次材料，公开反馈只附脱敏结论。
