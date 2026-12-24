# 手型与指法方案桌面联调

> 本页保留当时版本的验收记录。当前桌面操作请看[演示与验收清单](handover.md)。

本地分支 `codex/strategy-hand-size-integration` 在 PR #12 基线上接入 C 的 `e1d3adc` 和 B 的 `b673e8f`。未修改上游包。

## 接口与结果管理

- 继续使用四步工作流。启动器通过 `/api/status` 的 `autoHandRouting` 和 `strategySupport` 判断服务是否可复用。默认从 8765 开始，遇到同项目旧四步服务时依次尝试后续端口，最多到 8775。显式指定端口时不自动切换。
- `POST /api/generate` 两种版本均支持 `handSize` 取 S、M、L。初学者版的 `strategy` 取 recommended、fewer_shifts、fewer_crossings。缺省按 M 和 recommended 处理。原版容许传入默认 recommended 并忽略，拒绝其他策略。原有请求保持兼容。
- 真实生成和逐音核验后，服务端按小节对目标起音的指法数字序列生成 `measureSignatures`。仅在同一次识谱且选段、手型、手别和旋律路由均相同时比较。整段相同的初学者候选合并，优先保留推荐。原版始终独立。
- 页面按需获取每个结果 ID 下的谱行、PDF 和 MusicXML。三者均加载成功后才开放确认。下载使用当前页面内存中的同一套文件，条件变更后释放旧资源。调整设置期间暂存原结果以支持取消。服务端同一时刻处理一项任务，页面等待已发出的请求结束并跳过队列中已取消的操作。已开始的计算可能延长后一次操作的等待时间。

## 复验记录

1. 安装项目依赖后运行 `python -m unittest discover`，42 项通过。用 `python -m unittest verify_generation_matrix` 检查普通及反转手别的 MusicXML 样例，2 份 × 3 手型 × 3 手别 × 4 种生成方式共 72 组通过。该检查覆盖后台生成、逐音核验、SVG、PDF 可打开以及 MusicXML 与排版输入一致，不代表浏览器逐组运行。
2. 使用 `launch.ps1 -NoBrowser` 在独立端口启动，Edge 自动化上传 `docs/acceptance/marked-input.png`，实际识谱，选第 2–5 小节、双手、偏小、初学者版。快速点击少换位和少穿指，少穿指与推荐相同，合并成功。查看原版再返回，编辑手型后取消，确认并下载两种格式。返回第二步改为偏大、仅左手，重新生成，在 375 像素宽度查看。回到第一步更换为 `omr/fixtures/score.png`，重新识谱，选择标准、仅右手、原版，成功生成。
3. 差异测试采用 `fingering/test_strategies.py` 的两份自编练习。仅在测试浏览器中用其 MusicXML 经 `four_step_recognition` 生成的结果代替截图识谱响应。生成、核验和排版均使用实际服务。分别选择标准、右手、初学者版和对应备选，测试中注入一次 HTTP 422 后确认旧下载不可用，重试成功，预览切换。两份 PDF 和两份 MusicXML 的实际浏览器下载与对应结果 ID 的服务端资源逐字节一致。修改手型重新生成后回到推荐。开启减少动态效果时无活动动画。
4. 原桌面快捷方式仍指向旧工作树。当前验证覆盖启动脚本和独立 Edge，尚需项目经理部署后复验桌面快捷方式。没有真人试弹结论。
