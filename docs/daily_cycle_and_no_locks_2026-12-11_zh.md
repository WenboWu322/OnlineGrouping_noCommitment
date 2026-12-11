# 当日决策—当日执行，以及取消 lock（2026-12-11）

作者意见两点，都改了代码、计算与文章：

1. **执行的是当天的任务，不是 d+1 的任务**：可以当天决定、当天执行。
2. **取消 lock**：计划在执行日之前一直可以改，稳定性只“计价”，不“硬锁”。

对应提交在本文件所在仓库的 `main` 上；论文仓库只改 6.4.2 之后的内容（另有说明）。

---

## 1. 时间语义：从"d 日决定、d+1 日执行"到"d 日决定、d 日执行"

### 旧实现

`OnlineRunner.run()` 的顺序是：

1. 日初执行"前几天已经派给今天"的任务；
2. 取当天记录 `y_d`，更新滤波器；
3. 刷新任务；
4. `_plan(d)`，可排期范围 `[d + lead_days, …]`，`lead_days = 1`。

所以最早只能排到 `d+1`，论文里那句 "the tasks planned for day $d+1$ are dispatched" 就是这段代码。

### 新实现

`run()` 改成论文 §6.4.1 的日程：

1. **早晨**：滤波器只做时间更新，把状态推到当天（`_advance_filters(d)`），此时信息截止 `d-1`；
2. 刷新任务 → 触发条件判定 → 需要时求解，**可排期范围 `[d, …]`**（`lead_days = 0`）；
3. **执行当天被排到当天的任务**，世界前进一步；
4. 当天的记录 `y_d` 到达，用来校正滤波器；自己派的工在 `_known_interventions` 里预先锚定，不会被误判成外部补气。

关键点：**信息到行动的时延并没有变短**（旧：用截止 `d-1` 的信息在 `d` 决定 `d` 日的活；新：同样）。变的是**说法与索引**，以及由此带来的两个真实差别：

* 紧急（overdue）路径 `range(day + 1, T + 1)` → `range(day + self.lead, T + 1)`：过期任务今天就能派，比原来早一天。
* `_at_risk` 的 `earliest = day + self.lead`：风险裕度以当天为最早可执行日。

记录口径保持不变：**被排到的那一天，记录已是补气后的水平**（与第 5 章一致）。这是为什么把"取当天记录"放在执行之后，而不是像初稿那样放在决定之前——否则 `A^ref`/`A^floor` 会整体多算一天，和第 5 章不可比。

### 用到的最小改动

* `filter.TrendFilter.update()`：允许 `day == last_day`，表示"状态已经由时间更新推到当天，就地校正"；只把"回到过去"当错误。
* `controller.OnlineRunner._advance_filters(day)`：早晨的时间更新。
* `ScenarioConfig.lead_days` 默认 `1 → 0`，注释改为"决定与执行之间的提前期；0 = 同日"。
  第 4/5 章不读这个字段（`grep lead_days` 只命中 `config.py`/`controller.py`），因此第 4/5 章结果不受影响。
* `_emergency()`：起点改为 `day + self.lead`。

### 隔离检验（新 block：`timing`）

`python3 -m online_grouping.trigger_study --block timing --m-risk 2 --L-per 5 --tag _op2 --seeds 30`

同一份代码、同样的种子与操作点，只把提前期设为 1 天（"前一天决定第二天"）与 0 天（论文的做法）各跑一遍，逐种子配对比较，输出 `results_triggers/timing_op2/`。这样时间语义的影响可以和取消 lock 的影响分开归因，见 §4。

---

## 2. 取消 lock

* `PolicyConfig.lock_days`（`L^lock`）字段与校验删除。
* `grouping.WindowSpec.lock_until`、`WindowSpec.locked()`、Gurobi 的 `lock_{n}` 等式约束、SciPy 分支的大 M 强制、以及 `SolveResult('infeasible', model='lock-check')` 全部删除；`ch5.py` / `ch5_study.py` 里多余的 `lock_until=None` 一并去掉。
* `controller._build()`：不再传 `lock_until`。锚定项保留，仍是 S3→S4→S5 消融里唯一被开关的机制。
* 已宣布日期不再"不可移动"：若某天宣布的日期已不在可行域内，仍然记 `commitment_released`，它只影响锚定代价与 `N^chg` 的统计，不再产生硬约束。
* 敏感性臂 `nolock_S5`（`policy.lock_days=0 policy.eta_stab=0.0`）改名为 `noanchor_S5`（`policy.eta_stab=0.0`），`run_experiments.sh` 与 `tex_table.py` 同步。

---

## 3. 与旧的等价性检验：现在应当"不相等"

`results_triggers/prechange_reference/` 与 `--block verify` 检验的是**触发集精简**没有改变其它一切。它冻结在"旧时间语义 + 有 lock"的代码上。本次两项改动都是**行为改动**，所以：

* 不要指望 `verify` 继续返回 `identical = true`；它现在报出的差异就是本次改动的效果，属于预期。
* 历史结论保持原样（`results_triggers/verify/equivalence.json` 不改写），本报告说明它适用的边界。
* 新的对照改由 `ablation_op2`（触发集）与 `timing_op2`（提前期）给出，都是逐种子配对。

---

## 4. 数字

操作点仍为 `m^risk = 2` 天、`L^per = 5` 天。

| 产物 | 目录 | 用途 |
|---|---|---|
| 主比较 | `results/main_op2/`，表 `results/tables_op2/tab_ch6_main_combined.tex` | 论文表 6.3 |
| 触发集消融 | `results_triggers/ablation_op2/` | 论文表 6.4 |
| 记录质量 | `results_triggers/robustness_op2/` | 论文表 6.5 |
| 提前期隔离 | `results_triggers/timing_op2/` | 本报告与正文一段 |
| 参数网格 | `results_triggers/grid_op2/`，图 `results_triggers/figures/fig_ch6_triggers.pdf` | 论文图 6.3 |
| 逐日轨迹 | `results_triggers/trace_op2/` | 触发机制叙述 |

一句话结论（数字见 `results_triggers/timing_op2/timing_summary.csv` 与 `ablation_op2/summary.csv`）：

实测（30 配对种子，操作点；`timing_op2/timing_summary.csv`）：

* 提前期 0 天相对 1 天：成本几乎不动（A +2.9%、B −1.1%、C −0.0%、D +0.5%，均不显著）；暴露 `A^ref` 下降 3.4–17.1 天（相对减少 11%–25%）；改动日期 `N^chg` 减少 24%–34%；求解次数减少 2.2–3.6 次。机制：当天决策可以当天处理夜间恶化；同时"为明天安排的日期在明天必须重排"这一强制改动被消除。
* 取消 lock 之后：稳定性完全由 `η^stab` 与触发次数决定。实测 `S5_proposed` 的 `N^chg` 为 33/33/99/71（A/B/C/D 均值），即 interval 策略 `S2` 的 103/125/366/315 与 daily 策略 `S6` 的 135/132/335/278 的 23%–32%；`commitment_released`（已宣布日期变得不可行而被放弃）中位数每 run 3–7 次，全部计入 `N^chg` 与 shift 成本。`S5_proposed` 的 `below_min_days` 在四个 instance 上均为 0。

### 顺序不变量与逐任务证据（`online_grouping.daily_cycle_check`）

`python3 -m online_grouping.daily_cycle_check --variant D_high_cluster --seed 3`

它监视一次真实运行，检查四件事：任何一次规划都不早于当天记录被读取；规划不会把任务放到已经过去的日子；某一天执行的正是当天规划放到那天的任务；当天记录在当天工作做完之后才进入滤波器。四项都必须为 0。随后它用同一份代码与同一种子跑一遍 `lead_days=1`，逐任务比较"实际执行日"，这就是当天周期收益的 trace 证据（例如 D seed 3：45 个任务更早执行、30 个更晚、21 个相同，`N^chg` 5 vs 47）。

配对显著性（30 种子，Wilcoxon，`timing_op2/rows.csv`）：成本四个 instance 全部不显著（p = 0.061 / 0.651 / 0.51 / 0.517）；`A^ref` 全部显著（p ≤ 0.012，dense 两个 ≤ 8e-4）；`N^chg` 与 `fallbacks` 全部显著（p ≤ 7e-4）。

### 配置默认值（同日更新）

`PolicyConfig.risk_margin_days` 默认从 0 改为 **2 天**，即论文研究使用的操作点；`scenario.lead_days` 默认 0。因此 `./run_experiments.sh` 不加 `EXTRA` 就是论文的那套配置。`verify` 显式把 `risk_margin_days` 钉回 0，因为 960 次运行的冻结参考是在 0 上产生的（该参考同样早于当天周期与去锁，已不能当等价校验读，见 §4）。

## 5. 复现

```bash
# 主比较（操作点）
python3 -m online_grouping.experiment --seeds 30 --jobs 18 --out results/main_op2 \
        --set policy.risk_margin_days=2 policy.replan_max_interval=5
python3 -m online_grouping.tex_table --results results/main_op2 --out results/tables_op2
# 触发集 / 记录质量 / 提前期 / 网格 / 轨迹
python3 -m online_grouping.trigger_study --block ablation   --m-risk 2 --L-per 5 --tag _op2 --seeds 30 --jobs 18
python3 -m online_grouping.trigger_study --block robustness --m-risk 2 --L-per 5 --tag _op2 --grid-seeds 20 --jobs 18
python3 -m online_grouping.trigger_study --block timing     --m-risk 2 --L-per 5 --tag _op2 --seeds 30 --jobs 18
python3 -m online_grouping.daily_cycle_check --variant D_high_cluster --seed 3   # 顺序不变量 + 逐任务证据
python3 -m online_grouping.trigger_study --block grid       --m-risk 2 --L-per 5 --tag _op2 --grid-seeds 20 --jobs 18
python3 -m online_grouping.trigger_study --block trace      --m-risk 2 --L-per 5 --tag _op2 --jobs 18
python3 -m online_grouping.trigger_report --latex --tag _op2 --channel-seeds 20
```
