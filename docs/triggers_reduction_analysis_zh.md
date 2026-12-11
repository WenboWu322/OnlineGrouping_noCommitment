# 第 6 章 §6.4.2 重规划触发条件精简 —— 代码改动、实验设计与结果分析

日期：2026-12-10。代码仓库：`OnlineGrouping_noCommitment`（本文件所在仓库）。
**论文仓库 `thesis-overleaf` 本次一个字都没有改。**

> **2026-12-11 更新**：本文件的数字来自当天及之前的运行（`results*/*_op`、`results_triggers/{ablation,grid,robustness,trace}/`）。
> 此后控制器改成了"当天决策、当天执行"（`scenario.lead_days=0`）并删除了 lock 机制，论文正文引用的数字已全部改为
> `results*/*_op2` 一代的结果，见 `docs/daily_cycle_and_no_locks_2026-12-11_zh.md`。
> 触发集精简这一结论方向没有变，但具体数值、以及论文中的章节编号（Trigger Conditions 现为 §6.4.3）已不同。
> `results_triggers/key_numbers.json` 是本报告当时的汇总，保留不动。

对应论文位置：`STOCHASTIC PROBLEM EXPLORATION` §6.4.2 Trigger Conditions（`subsec:unc-triggers` 一带，§6.4.3 算法 `alg:unc-online` 里的 `\IF{a trigger condition holds}`）。

---

## 1. 做了什么（一句话）

把 §6.4.2 列出的 6 条触发条件收敛为**只保留第 4 条 small risk margin 与第 6 条 maximum interval**，并把所有下游计算（触发判定、任务创建后的排期逻辑、日志、指标、实验驱动、结果汇总）改到新语义上；同时用 960 次运行的逐值等价校验证明**除触发语义外什么都没变**；随后围绕只剩的两个旋钮 m^risk 与 L^per 做了消融、网格、稳健性与逐日 trace 四组实验。

---

## 2. 触发条件的现状与差距（改动前的代码事实）

改动前 `controller._trigger()`（原 592–622 行）的实际行为与论文六条并不齐：

| 论文条目 | 代码里的实现 | 改动前状态 |
|---|---|---|
| 1 Initial plan | `if self.last_solve_day is None: reasons.append('initial')` | **无条件触发**（不受 `replan` 模式约束） |
| 2 Open task | `if any(t.assigned is None …): 'unassigned'` | **无条件触发**，且是实际主力（见 §7：占 70–80% 的求解） |
| 3 Retained date not admissible | 没有独立条件；靠 `unassigned` + `_partition` 的 overdue 分支 + 求解器 infeasible 回退间接实现 | 未显式建模 |
| 4 Small risk margin | `deadline - assigned <= risk_margin_days` | 仅 `replan='event'` 时判定，且**要求任务已有日期**（`t.assigned is not None`） |
| 5 Drift | `abs(tau0 - tau0_at_solve) >= replan_drift_days` | 仅 `event` 模式 |
| 6 Maximum interval | `policy.replan_max_interval` **声明了、校验了、写进文档了，但控制器从未读取**；只有 `replan='periodic'`（第 5 章家族 S2）走 `Strategy.periodic_days=7` | **论文条件 6 在 event 模式下等于没有实现**（bug） |

两个后果值得记在论文的讨论里：

* 所谓 "event-triggered" 在数值上其实是 "as soon as a task shows up"（条件 2 主导），180 天里求解 59–104 天，接近隔天重解；
* "计划最多 L^per 天重解一次" 这句话此前没有对应实现，任何关于它的表述都不来自实验。

---

## 3. 代码改动清单（文件 → 具体位置）

### `online_grouping/config.py`
* 文件头新增 `TRIGGER_NAMES` 与 `trigger_names()`（约 25–52 行）：触发条件名的唯一词表，带注释把每个名字对应到论文条目；配置期校验，写错名字直接报错（原来写错会静默退化成"永不触发"）。
* `PolicyConfig` 的 rolling replanning 段（约 129–146 行）：
  * `replan_max_interval` 注释改为 `L^per`（真正的论文符号），并且现在真的被使用；
  * `risk_margin_days` 注释改为 `m^risk`（Ch.6 cond. 4）；
  * **新增 `triggers: str = 'margin,periodic'`** —— 新默认即精简后的集合。
* `Config.validate()`（约 181–185 行）新增对 `policy.triggers` 的校验。

### `online_grouping/controller.py`
* 模块级新增 `BOOKKEEPING_TRIGGERS = ('initial','unassigned','overdue')`（约 61–68 行）并说明：这三条不是设计选择而是记账必需；第 5 章家族一直带着它们，精简后的第 6 章 event 集合不带，改由风险裕度条件兜住同样的局面。
* `Strategy`（约 26–42 行）：`periodic_days: int | None = None`（`None` 表示取 `policy.replan_max_interval`）、新增 `triggers: str | None = None`、`key()` 加入 `triggers`。
* 新增 `OnlineRunner._triggers()`（约 592–608 行）：解析启用的条件；`daily`/`periodic` 两个粗模式保持原语义（`periodic` 仍带 `BOOKKEEPING_TRIGGERS`），因此 **S1/S2/S6/S7 这些基线行为不变**。
* 新增 `OnlineRunner._max_interval()`：L^per 的解析入口（修掉 §2 的 bug）。
* 新增 `OnlineRunner._at_risk()`：**条件 4 的新实现**，对已有日期的任务用 `deadline − assigned`，对**尚未排期**的任务用 `deadline − 最早可执行日`；单位是"天"并写明原因（deadline 本身是压力基对象：机会约束下界触到 p_min 的那天，因此天裕度 = 压力裕度 ÷ 估计泄漏率）。
* 重写 `OnlineRunner._trigger()`：只按启用名单产生 reasons；`periodic` 同时承担首解（不再需要 `initial`）；`margin` 调用 `_at_risk`。
* `_plan()`：求解时写入 `n_at_risk`，并把每个"处于风险"的任务追加到新的 `RunResult.risk_log`（约 518–526 行）。
* `RunResult`：新增 `risk_log` 字段并注释说明为什么不能复用 `event_log`（`event_log` 在 run 结束时会被滤波器的 event 分类整体覆盖——这个坑顺手修掉了）。

### `online_grouping/policies.py`
* 文档表补充新的对照臂说明。
* 新增常量 `TRIGGERS_FULL = 'initial,unassigned,overdue,margin,drift'`（= 精简前的完整集合）。
* `S5_proposed` 不再写死触发集合 → 跟随 `policy.triggers`（= 新默认）。
* 新增三条对照臂：`S5_full`（精简前）、`S5_margin_only`（只有条件 4）、`S5_periodic_only`（只有条件 6）。
* 说明：所有 event 类臂（`S3`/`S4`/`S5`/`O1`）都跟随 `policy.triggers`，因为 §6.4.2 描述的是"方法"的触发集合，不是某一个臂的开关。

### `online_grouping/experiment.py`
* `KEY_METRICS` 增加 `solved_days`、`solved_share`、`mean_gap_solves`、`max_gap_solves`、`n_at_risk_events`（这样它们也会进 `summary.csv`）。
* `_one()` 每行新增 `solves_by_reason`（各条件触发次数的 JSON 计数）与上面几个量的计算。
* `_one()` 每行新增 **`triggers` 列**：记录该次运行**实际生效**的触发集合（从 `RunResult.triggers_effective` 取，而不是从配置取——策略可以自带集合，`S5_full` 就是）。触发条件成了配置项之后，同一 scenario+seed 可能因为这一项而给出不同数字，产物必须自证。

### `run_experiments.sh` / `README_ch6.md`（复现护栏）
* 脚本头部加了显式警示与 `EXTRA` 变量：默认触发集合已改为 `margin,periodic`，因此**照原样重跑不再复现已提交的 `results/` 与论文表格**；复现已提交数字需要
  ```bash
  EXTRA='--set policy.triggers=initial,unassigned,overdue,margin,drift' ./run_experiments.sh
  ```
  `EXTRA` 会追加到主对比、全部 sensitivity sweep 与 trace 三类调用上。
* `README_ch6.md` 的 “Regenerating everything” 后加了同样的说明，并指明受影响的臂：`S3_event_ch5win`、`S4_event_riskwin`、`S5_proposed`、`O1_oracle`（都是 `event` 臂，**有意**跟随方法默认值，因为 §6.4.2 定义的是方法的触发集合，信息价值与 oracle 对照必须落在同一集合内才有意义）；`daily`/`periodic`/`none` 三类臂不受影响。
* **第 4、5 章结构上不受影响**：`ch5.py`、`ch5_study.py` 直接调用 `grouping.solve_window`，完全不经过在线控制器（已核对：两文件中 `OnlineRunner` 出现次数为 0），所以第 5 章臂的语义不可能随默认值漂移。

### 新增文件
* `online_grouping/trigger_study.py` —— 实验驱动，五个 block：`verify`、`verify-report`、`ablation`、`grid`、`robustness`、`trace`。
* `online_grouping/trigger_report.py` —— 把 `results_triggers/` 里的 CSV 汇总成报告引用的全部数字，写 `results_triggers/key_numbers.json`。
* `README_triggers.md` —— 仓库内的精简说明与复现命令。
* `docs/triggers_reduction_analysis_zh.md` —— 本文件。

---

## 4. 关键设计决策（为什么这样改）

**D1 只保留 4 和 6 之后，系统还能不能跑？**
不能——如果照字面把条件 2 删掉，进入窗口的任务永远没有日期，而原条件 4 又要求"已有日期"才判定。所以把条件 4 扩展到未排期任务（`deadline − 最早可执行日`）。这不是加回一条新条件，而是让条件 4 覆盖"压力即将跌破安全裕度"的原始语义：论文里写的是 λ(t^plan−d) 的压力裕度，对没有 t^plan 的任务，自然用"最早还能做的日子"代入。

**D2 首解怎么办？**
由 `periodic` 承担：`last_solve_day is None` 时 `d − last_solve_day ≥ L^per` 天然成立。于是条件 1 不再作为独立名字存在，两条条件在字面上就是全部。

**D3 为什么风险裕度用"天"而不是"bar"？**
代码里 `deadline` 已经是压力基对象（机会约束下界第一次触到 `p_min` 的那天），天裕度等价于压力裕度除以速率估计，好处是不同泄漏率的气室可以用同一个 `m^risk` 阈值；否则要为 bar 与 rate 各设一套参数，敏感性轴也要翻倍。这条与论文 §6.3 的 λ 定义不冲突，属于实现层的等价变形，需要在论文里补一句说明。

**D4 为什么不直接删掉旧条件的代码？**
两个原因：(a) 已发表的第 6 章数字来自旧集合，必须可复现（`--set policy.triggers=initial,unassigned,overdue,margin,drift` 或 `S5_full`）；(b) 精简掉多少东西，本身需要一个对照臂才能量化。因此旧条件保留为可选名单，默认不启用。

**D5 第 5 章家族不受影响**
`S1_reactive`（daily）、`S2_periodic`、`S6_daily`、`S7_static` 走 `replan` 粗模式分支，`periodic` 分支保留 `BOOKKEEPING_TRIGGERS`；等价校验里这四个臂同样逐值相同（§5）。

---

## 5. 等价性验证（改动没有波及其他任何东西）

流程：先用**改动前**的代码跑一份冻结参照 `results_triggers/prechange_reference/`（4 个场景族 × 30 seed × 8 个策略 = 960 次运行），再在**改动后**的代码上以旧触发集合重跑同样的 960 次运行，逐字段比对。

```
[verify-report] 960 runs, 60480 fields, mismatches=none
{"runs":960,"reference_runs":960,"fields_compared":60480,
 "mismatched_fields":{},"identical":true,
 "ignored_fields":["solver_seconds","wall_seconds"]}
```

唯一被排除的是两个计时字段：首次比对时 2040 处差异**全部**落在 `wall_seconds`（960/960）与 `solver_seconds`（840/960，因 CPU 负载波动，最大相对差 242%）；模型量（总成本、各类分项成本、dispatch 数、干预数、低于报警/低于下限的天数、求解次数、计划改动次数、PICP、MAE、回退计数、fallbacks_by_reason 字符串……）零差异。

复现：`python3 -m online_grouping.trigger_study --block verify`（重跑约 9 分钟），或只重算结论 `--block verify-report`。

---

## 6. 实验设计

配对设计：同一 seed 决定同一条世界线（泄漏率、冲击、噪声、缺测），所以所有比较都是**配对**的，用 Wilcoxon 符号秩检验；`experiment.py` 与 `trigger_study.py` 都直接输出 p 值与平均差。

| block | 问题 | 规模 | 变量 |
|---|---|---|---|
| verify | 新代码 + 旧触发集合 ≡ 旧代码？ | 4 变体 × 30 seed × 8 臂 = 960 | 只有代码版本 |
| ablation | 去掉 1/2/3/5 之后代价是什么 | 4 变体 × 30 seed × 7 臂 = 840 | 触发集合（7 个臂） |
| grid | 只剩两个旋钮时它们各自做什么 | 2 变体 × 20 seed × (5 m^risk × 5 L^per) = 1000 | m^risk ∈ {0,1,2,3,5} 天；L^per ∈ {3,5,7,10,14} 天 |
| robustness | 数据更差时精简是否仍站得住 | 5 通道 × 20 seed × 2 臂 = 200 | 通道：clean/noisy/missing20/shock/eps25 |
| trace | 到底是哪条条件在哪天触发 | 2 变体 × 3 seed 的逐日对照（1080 行） | — |

场景族（沿用第 6 章定义）：A 低密度均匀、B 低密度聚集、C 高密度均匀、D 高密度聚集；D 是合并收益最大、也是触发条件最敏感的场景。

指标口径：
* `total_cost` = 设置成本 + 偏移惩罚 + 紧急成本（`metrics.cost_metrics`）；
* `below_ref_days` / `below_min_days` = 气室·天 数，分别低于补气报警水平 `p_ref`、低于下限 `p_min`（安全类指标，越小越好）；
* `plan_changes` = 已宣布日期被改动的次数（计划稳定性/可执行性代理）；
* `solver_calls`、`solved_days`、`mean/max_gap_solves` = 计算代价与重解节奏；
* `emergency_cost` = 提前期不足导致的额外成本（`emergency_extra = 200`/次）。

---

## 7. 结果

### 7.1 消融（30 seed，均值）

D_high_cluster（最敏感场景）：

| 臂 | total_cost | 紧急成本 | <p_ref 气室·天 | <p_min 气室·天 | plan_changes | solver_calls |
|---|---|---|---|---|---|---|
| S7_static（从不重解） | 17 468.3 | 0.0 | 2353.2 | **688.5** | 0.0 | 1.0 |
| S3_event_ch5win（第 5 章窗基线） | 3046.5 | 26.7 | 62.2 | 0.0 | 15.5 | 26.9 |
| **S5_full（精简前）** | **2963.7** | 0.0 | 52.9 | 0.0 | 209.2 | 101.8 |
| S5_periodic_only（只条件 6） | 3112.7 | 33.3 | 57.2 | 0.0 | 2.1 | 23.4 |
| S5_margin_only（只条件 4） | 10 604.2 | 406.7 | 901.8 | 0.0 | 1.4 | 5.8 |
| **S5_proposed（精简后 4+6）** | **3192.2** | 53.3 | 57.2 | 0.0 | **6.9** | **26.2** |
| S6_daily（每天重解，自适应上界） | 2929.7 | 13.3 | 55.9 | 0.0 | 259.0 | 157.2 |

四个场景族上"精简后 vs 精简前"的配对结果：

| 场景 | 总成本 精简后−精简前 | p | 相对 | solver_calls | p | plan_changes | p | <p_min 天 |
|---|---|---|---|---|---|---|---|---|
| A 低密度均匀 | +78.3 | 0.058（不显著） | +3.4% | 69.4→25.2（−63.7%） | 1.7e-6 | 67.5→5.4（−92.0%） | 1.7e-6 | 0 → 0 |
| B 低密度聚集 | +63.7 | 0.178（不显著） | +3.8% | 61.1→18.8（−69.2%） | 1.7e-6 | 86.2→3.6（−95.8%） | 1.7e-6 | 0 → 0 |
| C 高密度均匀 | +173.0 | **0.00074** | +4.8% | 119.2→28.6（−76.0%） | 1.7e-6 | 268.9→7.8（−97.1%） | 1.7e-6 | 0 → 0 |
| D 高密度聚集 | +228.5 | **0.00096** | +7.7% | 101.8→26.2（−74.3%） | 1.7e-6 | 209.2→6.9（−96.7%） | 1.7e-6 | 0 → 0 |

结论：

1. **安全不损失**：所有在线臂（含精简后）在四个场景族上 `below_min_days` 都为 0；从不重解的 S7 会失守 641.6–688.5 气室·天。也就是说"要不要重解"决定安全，"用哪几条条件重解"不决定安全。
2. **计算与稳定性大幅受益**：求解次数降 64–76%，计划改动次数降 92–97%（后者是现场真正在意的：改一次计划意味着改一次进站/停电安排）。
3. **代价集中在高密度场景**：A/B 的 +3.4%/+3.8% 不显著；C/D 的 +4.8%/+7.7% 显著。绝对额 D 是 +228.5（≈7.7%），其中紧急成本从 0 涨到 53.3（p=0.10，不显著，量级约 0.27 次/运行）。
4. **条件 4 单独使用不可行**：`S5_margin_only` 成本 1.06 万–1.20 万（3.4–7 倍）、180 天里只求解 2.4–6.9 次、低于报警水平 880–1110 气室·天。原因很直白：没有周期性兜底时，合并（跨气室共用同一次进站）完全不会被"发现"，设置成本项形同失效（设置成本只花 1126.7 vs 精简前 2176.7，其余全是偏移惩罚 9070.8）。
5. **条件 6 承担了绝大部分工作**：`S5_periodic_only` 与精简后（4+6）的成本差在 −0.2%~+2.5% 之间（D 上 3112.7 vs 3192.2）。也就是说在 m^risk=0 时，条件 4 目前主要起"补漏"作用（见 7.4 的裕度分布）。

### 7.2 只剩两个旋钮：m^risk × L^per 网格（20 seed）

D_high_cluster，`total_cost`（行 m^risk，列 L^per）：

| m^risk \ L^per | 3 | 5 | 7 | 10 | 14 |
|---|---|---|---|---|---|
| 0 | **2906.2** | 3191.0 | 3195.0 | 3395.5 | 3374.2 |
| 1 | 2944.8 | 3052.2 | 3149.8 | 3338.5 | 3410.2 |
| 2 | **2873.5** | 3004.0 | 3118.2 | 3344.5 | 3550.0 |
| 3 | 2929.8 | 3084.8 | 3095.2 | 3245.5 | 3517.0 |
| 5 | 2919.5 | 2966.8 | 2981.8 | 2995.5 | **3013.2** |

`solver_calls`：

| m^risk \ L^per | 3 | 5 | 7 | 10 | 14 |
|---|---|---|---|---|---|
| 0 | 55.6 | 34.5 | 25.9 | 19.1 | 13.5 |
| 1 | 61.1 | 40.5 | 30.4 | 23.0 | 15.8 |
| 2 | 71.6 | 49.0 | 39.5 | 29.1 | 21.9 |
| 3 | 91.2 | 75.3 | 63.1 | 50.4 | 37.1 |
| 5 | 146.3 | 140.6 | 134.5 | 125.6 | 122.8 |

低于报警水平的气室·天：

| m^risk \ L^per | 3 | 5 | 7 | 10 | 14 |
|---|---|---|---|---|---|
| 0 | 51.2 | 47.6 | 57.0 | 58.1 | **108.2** |
| 1 | 51.0 | 46.5 | 46.4 | 52.3 | 110.8 |
| 2 | 48.9 | 44.6 | **39.6** | 47.5 | 105.5 |
| 3 | 49.5 | 45.5 | 41.1 | 49.4 | 95.0 |
| 5 | 54.2 | 54.5 | 53.2 | 50.6 | 51.2 |

`plan_changes`（越小越稳）：m^risk=0、L^per=7 时只有 7.2；m^risk=5、L^per=3 时 241.7。

读法与机制：

* **L^per 是主杠杆**：m^risk=0 时，L^per 从 3 放到 10，成本 2906→3396（+17%），暴露 51→58，L^per=14 时暴露翻倍到 108。
* **m^risk 是 L^per 的替代品，而不是免费午餐**：m^risk=5 时成本对 L^per 几乎不敏感（2920–3013），因为风险裕度把"该重解了"这件事提前喊出来了；代价是求解次数飙到 123–146（接近每天重解）且计划改动次数 199–242（稳定性红利全丢）。
* **帕累托最优点**：
  * 最低成本：m^risk=2、L^per=3 → 2873.5，72 次求解；**同时优于精简前**（2963.7、102 次），即成本更低、求解更少；
  * 最低暴露：m^risk=2、L^per=7 → 39.6 气室·天，3118.2，39.5 次求解；
  * 均衡（推荐起点）：m^risk=2、L^per=5 → 3004.0、49 次求解、暴露 44.6、改动 63.8；
  * 最低求解：m^risk=0、L^per=14 → 13.5 次求解，但成本 +14%、暴露 +89%，不推荐。
* **A_low_uniform 上结论同型但幅度小得多**（成本区间 2258–2429，约 ±3.5%；最低点 m^risk=2、L^per=3 → 2258.2；最低暴露 m^risk=3、L^per=5 → 20.6）。低密度场景气室少、任务疏，重解稀一点也追得上，这解释了为什么消融里 A/B 的差异不显著。

### 7.3 数据更差时（20 seed，D 场景，精简后 − 精简前）

| 通道 | Δcost | Δsolver_calls | Δ<p_ref 气室·天 | Δ紧急成本 | Δplan_changes |
|---|---|---|---|---|---|
| eps25（ε=0.25） | +174.5 | −76.1 | +3.1 | 0 | −206.2 |
| noisy（σ_meas=0.020） | +211.0 | −75.7 | +2.6 | 0 | −210.4 |
| shock（日冲击 0.005） | +503.8 | −86.8 | +11.9 | +100 | −228.8 |
| missing20（20% 缺测） | +615.5 | −87.4 | +4.7 | +450 | −245.8 |
| clean（无噪声/无缺测/无量化） | +618.5 | −18.4 | −2.2 | +550 | −38.8 |

* 精简后的计算与稳定性红利在所有通道都保持（求解次数 −75~−87 次，改动次数 −200~−246 次）。
* **代价随数据质量恶化而放大**：ε 放宽、噪声 → +6%/+7%；冲击 +17%；缺测 20% → +17%。原因清楚：预测越不准，`deadline` 抖动越大，靠"最多 L^per 天重解一次"去追赶一个不断移动的截止日，就比靠"每有风吹草动就重解"更容易错过合并窗口。
* **`clean` 通道是个异常点，需要后续单独查**：无噪声时两臂成本反而最高（10 405 / 11 024），且成本几乎全由紧急成本构成（4400 / 4950，约 22/25 次紧急）；精简后求解次数 120.2 次（比别的通道多得多）。这不像"数据更准所以更好"，更像滤波器在无噪声时的事件分类/重置行为（`jump_z`、innovation gate）与裕度判定相互作用，把任务推到紧急通道。**本报告只报告现象，不下结论。**

### 7.4 逐日 trace（2 变体 × 3 seed）

| 变体 | seed | 精简前求解天数 | 精简后求解天数 | 重合 | 只有精简前解 | 只有精简后解 | 精简后最大间隔 |
|---|---|---|---|---|---|---|---|
| A | 1 / 2 / 3 | 67 / 86 / 59 | 23 / 27 / 23 | 15 / 18 / 8 | 52 / 68 / 51 | 8 / 9 / 15 | 19 / 17 / 15 |
| D | 1 / 2 / 3 | 96 / 98 / 104 | 26 / 23 / 24 | 8 / 9 / 16 | 88 / 89 / 88 | 18 / 14 / 8 | 7 / 7 / 7 |

触发原因计数（6 次运行合计）：

* 精简前：A `unassigned 129`、`overdue 57`、`drift 59`、`margin 14`、`initial 3`；D `unassigned 223`、`overdue 89`、`drift 45`、`margin 16`、`initial 3`。
* 精简后：A `periodic 69`、`margin 4`；D `periodic 69`、`margin 4`。

三条解读：

1. 旧集合里 **70–80% 的求解由条件 2（open task）单独引起**，条件 6 一次都没参与（它当时没接线）；"event-triggered" 实际是 "arrival-triggered"。
2. 精简后的求解节奏几乎是规则网格：D 上最大间隔恰为 7 = L^per，`margin` 只额外插进 4 次；A 上最大间隔 15–19 天，原因是**没有待处理任务时不做无谓求解**（`_trigger` 开头 `if not pending: return []`），周期上限只在有活可派时才约束节奏 —— 这点建议在 §6.4.2 明确写出来，否则与"最多 L^per 天"字面不符。
3. 两臂求解日重合只有 8–18 天：一旦排期不同，实际执行的日子不同，压力轨迹随之分岔，后续触发日自然错开；这不是 bug，而是"少重解"必然带来的路径差异（也解释了为什么成本差异是分布性的、需要配对检验）。

风险裕度触发时的裕度分布（`results_triggers/trace/risk_margin_events.csv`）：

| 臂 | 事件数 | slack 最小/最大 | slack<0 | 判定基准 |
|---|---|---|---|---|
| S5_full | 30 | −3 / 0 | 4 | 全部 `planned`（30） |
| S5_proposed | 8 | −3 / 0 | 3 | `planned` 5，`earliest_feasible` 3 |

`m^risk = 0` 时触发点的 slack 全都 ≤ 0，即**当前默认的条件 4 是"事后"而非"预测"**：等没有余量才重解，甚至已经过了截止日 3 天。这正是 7.2 里 m^risk>0 能显著改善暴露与成本的原因。同时 8 个事件里有 3 个来自"D1 的未排期形式"——如果没有这个扩展，精简后的集合将无法给新到任务排期。

---

## 8. 建议（论文侧后续，等你点名再动）

1. **两条都保留**，但把默认 `m^risk` 从 0 提到 **2 天**：m^risk=0 让条件 4 退化成事后触发，浪费了它的预测含义。
2. **L^per 按场景族给值**：高密度/聚集（C、D）用 **5**；低密度（A、B）7 或 10 都无显著差异。若只想给一个值：D 上 (m^risk=2, L^per=5) 的成本 3004、求解 49、暴露 44.6，相对精简前 2963/102/52.9 是"成本 +1.4%、求解 −52%、暴露 −16%"。
3. §6.4.2 里条件 1/2/3 建议改写成"前提条件/兜底路径"而不是与 4、6 并列的触发条件：实验显示它们贡献了旧方法 70–80% 的求解次数，把它们称作"触发条件"会让人以为它们与设计选择有关。
4. 条件 6 需补一句"仅当存在待处理任务时生效"，否则与实际实现不符（A 场景最大间隔 15–19 天）。
5. 条件 4 的实现是天裕度，需在文中把 λ 形式与天裕度形式等价起来（一句话：deadline 是 λ 触到 p_min 之日）。
6. 第 6 章现有正文/表里的数字来自旧集合。要切换到精简后：重跑 `--block all`（约 25 分钟 @16 进程）后 `tex_table.py` + `sync_thesis_assets.sh`。要复现旧数字：`--set policy.triggers=initial,unassigned,overdue,margin,drift`，或直接用臂 `S5_full`。
7. `clean` 通道异常（§7.3）建议单独开一次排查（滤波器事件分类 × 裕度判定），我没有动滤波器代码。

---

## 9. 产物与位置

| 路径 | 内容 |
|---|---|
| `results_triggers/prechange_reference/` | **改动前**的冻结参照，960 runs（等价校验的基准，勿用新代码重生成） |
| `results_triggers/verify/` | 新代码 + 旧触发集合的 960 runs、`summary.csv`、`equivalence.json` |
| `results_triggers/ablation/` | 840 runs 逐运行 `rows.csv` + `summary.csv`（含对 `S5_full` 的配对检验） |
| `results_triggers/grid/` | 1000 runs `rows.csv` + `grid_summary.csv/json`（m^risk × L^per 矩阵） |
| `results_triggers/robustness/` | 200 runs `rows.csv` + `channel_summary.csv` |
| `results_triggers/trace/` | `decision_days.csv`（逐日两臂对照，1080 行）、`risk_margin_events.csv`（裕度事件明细） |
| `results_triggers/key_numbers.json` | 本文件所有引用数字的单一来源 |
| `results_triggers/*.log` | 各 block 的运行日志。注意 `study_run.log` 末尾带一次**已失败的早期 robustness 尝试**（`TypeError: ScenarioConfig.__init__() got an unexpected keyword argument 'sigma_meas'`）：`sigma_meas`/`p_missing`/`quantisation` 是 `PolicyConfig` 字段而非 `ScenarioConfig` 字段，该 bug 在报告所列结果产出之前已修正，正式结果见 `robustness_run.log` 与 `robustness/`；日志按原样保留作为证据 |

复现（约 25 分钟，16 进程）：

```bash
python3 -m online_grouping.trigger_study --block all --seeds 30 --grid-seeds 20 --jobs 16
python3 -m online_grouping.trigger_report          # 重出 key_numbers.json 与表格
python3 -m online_grouping.trigger_study --block verify-report   # 只重算等价性结论
```

## 10. 已知局限

* 结论在 4 个合成场景族上成立，参数量（180 天、30 气室）与第 6 章既有一致；真实 RTE 记录上的验证仍待第 6 章大规模仿真（HPC）那一并做。
* `total_cost` 的权重（`c_set`、`eta_minus/eta_plus`、`emergency_extra`）未做敏感性；成本结论的显著性会随权重变，`plan_changes` 与 `solver_calls` 的结论不会。
* 条件 3（保留日期不再可行）没有单独臂，它的影响混在 `S5_full` 里。
* 等价校验覆盖的是 `rows.csv` 的 63 个字段；`decision_log`/`solver_log` 的逐日记录未逐值比对（`n_at_risk` 是新字段，旧数据无对应）。
