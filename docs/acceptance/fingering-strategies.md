# 初学者候选指法与接入复验

基于 PR #12 和 C 的 `e1d3adc`，依赖见[手型适配](hand-profiles.md)。未修改上游。核对本机安装包与固定提交 `6fb0e2114d7b21f75c0be5208172e1243a57323e`，pianoplayer 目录顶层 Python 源文件统一换行后相同。

## 算法

沿用[推荐方案](../../baseline/beginner.md)的动态规划状态、遍历顺序、换位阈值、偏离原版代价 0.12 和两音运动代价系数 0.25。每手以相同手型生成原版参照、求解和统计。锚点直接读取原谱有效指法。左手只镜像运动计算的副本，统计在原始音高上按方向判断。无休止时执行上游 Hand.skip，只有实际释放后至少十六分音符长的完整休止允许重新落手。休止不计穿指。沿用原有写回及逐音核验。

| 求解轮次 | 普通换位 | 休止换位 | 连续换位附加 | 穿指附加 |
| --- | ---: | ---: | ---: | ---: |
| 推荐 | 2 | 0.35 | 4 | 0.6 |
| 少换位第一档 | 4 | 1 | 6 | 0.6 |
| 少换位第二档 | 8 | 3 | 10 | 0.6 |
| 少穿指第一档 | 2 | 0.35 | 4 | 3 |
| 少穿指第二档 | 2 | 0.35 | 4 | 8 |

每次仅求请求的策略。先求推荐路径，目标非零时再对所选备选策略求两次最优路径。每档沿用原有动态规划，最多三轮，无需枚举所有指法。较轻权重允许小幅调整，较重权重用于尝试跳出推荐解。有限权重搜索可能漏掉其他可行路径。

逐手筛选。两种备选均要求连续换位不增加，整段与单步峰值的上游运动代价均不超过推荐的 115%。15% 是工程保护阈值，尚无试弹标定。少换位必须减少总换位，再比较连续换位、休止换位优先、穿指和运动代价。少穿指必须减少两类穿指合计，最多增加一次换位，再按连续换位、总换位、休止换位优先和运动代价筛选。并列先取较轻权重。无改善则沿用推荐。上游运动模型和相邻转指检查无法保证每位用户实际弹奏舒适。

## D 与验收接入

- 前端 handSize 对应 CLI `--hand-size S|M|L`，缺省 M。模式 `--mode original|beginner` 缺省 original。策略 `--strategy recommended|fewer_shifts|fewer_crossings` 缺省 recommended。原版忽略合法策略，非法枚举由 CLI 拒绝。
- Python 的 `beginner_fingers(line, original, rests, side="right", hand_size="M", strategy="recommended")` 返回指法列表。需要实际策略时使用同参数的 `choose_fingers`，显式传齐六项，返回指法和实际策略。
- CLI 成功标准输出 JSON 增加 hand_size、strategy 和 metrics。strategy 表示请求的初学者策略。metrics.right 或 metrics.left 下的 effective_strategy 表示本手实际方案。原版两处策略均为 null。每手的 shift、rapid_shift、shift_during_rest、crossing 分别为换位、连续换位、休止换位和穿指，fingers 为起音顺序的整数数组。旧 --report 和 --annotation-plan 格式保持不变。
- 基线 server.run 丢弃成功输出。D 如需统计，应在内部捕获成功 JSON，区分标准错误和标准输出，继续独立验证原有逐音计划。严禁向普通用户透传调试数据。同一输入、选段、手别路线和手型下，按右、左固定顺序比较各手 fingers 数组去重，优先保留推荐。仅比较实际指标后显示减少量。手型、版本或策略切换须使旧下载失效。

## 实测与复现

运行 `python -m unittest discover`。新增测试用固定音型构造 MusicXML，同一谱分别请求三个策略。指标依次为换位、连续换位、休止换位、穿指。表中双谱表取 issue10 第 2–7 小节，每手 29 个起音，左右手计数相同，列出单手值。

| 样本 | 推荐 | 少换位 | 少穿指 |
| --- | --- | --- | --- |
| 自编休止练习 M 右手 | 3/0/2/1 | 2/0/1/1 | 3/0/2/1 |
| 自编穿指练习 M 右手 | 2/0/0/1 | 2/0/0/1 | 2/0/0/0 |
| issue10 S 每手 | 3/0/1/2 | 3/0/1/2 | 3/0/1/2 |
| issue10 M 每手 | 3/0/1/2 | 3/0/1/2 | 3/0/1/2 |
| issue10 L 每手 | 4/1/2/2 | 4/1/2/2 | 4/1/2/2 |

第一例消去一次休止换位，普通换位保持一次。第二例减少一次穿指，换位不变。issue10 两种备选均回退到推荐，同一手型只应展示一套。全锚定重复音练习三种策略均为 16 个 3 指。上述结果仅为算法复验。

在仓库根目录用 Python 运行以下 36 组 CLI 检查。原版刻意传少穿指参数，以验证忽略行为。双手每项须与单手独立结果相同。

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from fingering.test_hands import arguments
from fingering.test_fingering import run_cli

with TemporaryDirectory() as folder:
    for size in "SML":
        for mode, strategy in [("original", "fewer_crossings"), ("beginner", "recommended"),
                               ("beginner", "fewer_shifts"), ("beginner", "fewer_crossings")]:
            singles = {}
            for hand in ("right", "left", "both"):
                args = arguments(hand, mode, Path(folder, "out.xml"))
                result = run_cli(*args, "--hand-size", size, "--strategy", strategy)
                assert result.returncode == 0, result.stderr
                data = json.loads(result.stdout)
                assert data["hand_size"] == size
                assert data["strategy"] == (strategy if mode == "beginner" else None)
                if hand == "both":
                    assert data["metrics"] == singles
                    print(size, mode, strategy, singles, flush=True)
                else:
                    singles.update(data["metrics"])
```
