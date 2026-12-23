# 手型适配与 B、D 接入说明

## 调用边界

- Python 层使用 `from fingering.hand_profiles import HAND_SIZES, validate_hand_size`。有序元组为 `("S", "M", "L")`。校验返回原字符串，其他值（包括小写、空值、额外空格和上游扩展档）抛出 `ValueError`。上游会将未知值回退为 M，项目须在进入上游前校验。
- D 将请求字段 `handSize` 传给 `--hand-size`，B 可用 `choices=HAND_SIZES, default="M"`。仅缺省时使用 M。两种模式都传手型，仅初学者模式使用策略。更改手型后应使旧生成结果失效。
- B 对每条已分配的旋律调用 `original_fingers(line, start, end, hand=side, hand_size=hand_size)`。side 为 right 或 left，双手沿用现有循环，共用请求中的一个 hand_size。自动深度返回不完整时，固定深度 9 使用同档、从原始序列重新复制。原版没有 strategy 参数。
- B 在 beginner_fingers 和统计函数中均用 `Hand(line.target, side=side, size=validate_hand_size(hand_size))`。经 comparison 等中间调用同步传值，原版参照、初学者求解及两者统计须使用相同手型、音符范围、锚点、休止及延音信息。每次新建 Hand，避免复用姿态。保留相邻转移深度 2，skip 传该对象的 hf，ave_velocity 和 transition 使用该对象及其 frest。不另乘缩放系数。
- 建议保留 SHIFT_DISTANCE = 2 × 16.5 / 7，约两个白键中心距。位移已按手别取向并扣除对应手型的自然指距。固定阈值能让三档按同一键盘距离统计，另行缩放会同时改变统计口径。穿指仍单独触发换位。时间阈值及策略权重没有随手型调整的实测依据。

## 上游依据

对照 [PianoPlayer 固定提交](https://github.com/marcomusy/pianoplayer/tree/6fb0e2114d7b21f75c0be5208172e1243a57323e/pianoplayer)，本机 hand.py、core.py、models.py、musicxml_io.py 规范化 CRLF 后逐字节一致。

| 产品档位 | 上游 size | hf | 姿态跨度参数 | 跟随滞后上限 | 最小指距 |
|---|---|---:|---:|---:|---:|
| 偏小 | S | 0.64 | 13.44 | 1.60 | 0.096 |
| 标准（默认） | M | 0.82 | 17.22 | 2.05 | 0.123 |
| 偏大 | L | 1.00 | 21.00 | 2.50 | 0.150 |

后三列为上游模型内部的厘米参数，没有用于测量或划分用户手掌。产品无需采集身体信息。

1. models.AnnotateOptions.hand_size 默认 M。core.generate_hands 为所选侧创建 Hand，并按 depth 设置自动或固定搜索。Hand.generate 临时将左手 x 取反，在 finally 恢复。初学者直接调用运动代价时仍需使用镜像副本，统计使用原坐标和方向因子，避免二次镜像。
2. hand.Hand.__init__ 经 size_factor 设置 hf。第 1–5 指自然位置为 (-7, -2.8, 0, 2.8, 5.6) × hf。按下某指时，其余手指的自然目标取决于两指自然位置差。姿态更新还受 21、2.5、0.15 各乘 hf 所得的三个参数约束，跨度参数限制手指姿态，不能据此拒绝相邻音的大跳。
3. skip 对单音的同指、方向、黑键等检查不使用 hf。同一和弦内部分指对用 abs(键距) × hf / 0.8 与固定阈值比较，hf 越大该比较值越大。项目 select_line 已拒绝和弦，不能借此推断大手能通过更多单音跳进。
4. ave_velocity 从姿态副本开始，逐音计算下一指到目标的距离，除以绝对起音时间差加 0.1，再按指权和黑键系数调整并更新姿态。optimize_seq 对通过剪枝的候选比较平均代价。手型改变距离与姿态，可能改变排序，无需特意使结果不同。

## 复验

在安装项目依赖的环境运行 `python -m unittest -v fingering.test_hand_profiles` 和 `python -m unittest discover`。专项测试用临时自编 MusicXML 覆盖四组八音旋律、第四音带 3 指锚点及无锚点、两侧和三档。另用 issue10 双谱表在同一份解析结果上分别求解两手，检查上游返回的真实 Hand。重试测试只在第一次注入不完整结果，第二次调用真实求解器。双手共用参数的 CLI 和页面流程待 B、D 接入后复验。

无锚点音阶 C4 至 C5 的右手均为 12312345，左手均为 54321321。大跨度样例 C4 G4 C5 E5 | C5 G4 E4 C4 的实测如下。每行后三列是同一手型对三条右手候选的运动代价，越小越优。

| 手型 | 右手 | 左手 | 12353131 | 12354321 | 12454321 |
|---|---|---|---:|---:|---:|
| S | 12353131 | 51313135 | 3.235 | 3.346 | 3.517 |
| M | 12354321 | 53212345 | 2.888 | 2.738 | 2.904 |
| L | 12454321 | 53212345 | 3.093 | 2.417 | 2.292 |

相对 M，S 右手第 5–7 音从 432 改为 313，左手第 2、3、5、6、7 音不同。L 右手第 3 音 C5 从 3 改为 4，左手相同。八音短谱进入上游尾段逻辑，自动搜索使用深度 8。以下命令在仓库根目录进入 Python 后执行，可复核同一窗口内的代价排序。结果只反映模型计算，尚无真人试弹结论。

```python
from pianoplayer.hand import Hand
from fingering.score import original_fingers
from fingering.test_hand_profiles import MELODIES, melody

line = melody(MELODIES["大跨度"])
plans = [original_fingers(line, 1, 2, "right", size) for size in "SML"]
for size, plan in zip("SML", plans):
    hand = Hand(line.target, side="right", size=size)
    hand.depth = len(line.target)
    print(size, plan, original_fingers(line, 1, 2, "left", size),
          [round(hand.ave_velocity(p, line.target), 3) for p in plans])
```
