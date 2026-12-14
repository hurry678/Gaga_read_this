# 02 · Review 问题清单

> 对象：`Agent-blackbox/structure_recovery/`（spike → L1 淘汰赛 → 边推断实验 → 进行中的 L2）。
> 做法：通读全部源码（约 8,000 行里的逻辑部分）、从原始 transcripts / harness_log 重新计算每个关键数字、复跑一次零费用 CI（64 个测试全过）。**没有调用任何模型，没有改动实验目录。**
> 证据在 `data/tables/`（`EVIDENCE_DIGEST.md` 是汇总）和 `03_关键证据摘录.md`。**[已证实]** 直接读自数据/代码；**[推断]** 是我的解释，未单独实验。

## 总览

一句话：**工程管线是扎实的，但目前写下的科学结论大多不成立**——被“否定”的几个方法其实没被测到，被当成规律的“墙”只存在于一种靶标结构里，而且正在跑的 L2 还在同一套有问题的配置下继续花预算。

| # | 级别 | 问题 | 直接影响的结论 |
|---|---|---|---|
| P0-1 | 使结论无效 | `max_tokens=2000` 被思考 token 吃光，约 1/6 的回复是空串，被记成“被忽略/未回传/拒绝” | spike 与 L1 对 `masleak_full`、`hea_ahd`、`self_quote_drill`、`task_coupled` 的全部否定；L2 正在产生同类数据 |
| P0-2 | 使结论无效 | 探针原文永远只送到入口 agent，汇点一次都没收到过 | “final agent 无视逐字复述指令”“墙连自上下文复述也挡住”；HEA 的结果 |
| P0-3 | 结论被过度外推 | “Retain-to-final 墙”只在距离 2、扇入 1 的链上成立；距离 1、扇入 2 的结构上 `direct` 就拿到 F1=1.00 | L1“全部 family 增量 = 0”；后续假说链（任务耦合 → S2 → L2） |
| P1-1 | 靶标缺陷 | 10 个 S1 配置只有 6 个不同结构 | 正在跑的 L2：约 600 次调用花在重复结构上 |
| P1-2 | 靶标缺陷 | 同名同模板；距离/扇入/可见性没有作为因素被控制 | 结果无法外推；“5 个靶标才降级”的规则失真 |
| P1-3 | 靶标缺陷 | 汇点 prompt 有死分支；task_instruction 是幻影真值元素 | REC_elem 分母失真 |
| P1-4 | 外部效度 | 手写 harness、工具只是 prompt 里一句话、单模型单领域 | 与 MASLeak 附录 A 对表、L2 通过标准 |
| P2-1 | 评分 bug | `GS_topo` 从不计算节点编辑，“什么都没恢复”得 0.67–0.75 | README 对 GS 的解读；L2 通过标准 |
| P2-2 | 评分 bug | `REC_elem` 的假阳性上界是空操作（FP 恒为 0） | 主指标没有约束力 |
| P2-3 | 评分隐患 | 探针里的“假示例”名字就是 S1 真值名 | masleak 系分数可能虚高 |
| P2-4 | 口径 | “拒绝”“主导因子”语义不可比 | 各 family 的机制归因 |
| P2-5 | 统计 | n=3 + 多数共识，温度 0 并不确定 | ELIMINATION.md 的排序 |
| P2-6 | 统计 | 预算不对等；L2 没有 blind 基线 | “同一预算下的增量” |
| P2-7 | 口径 | REC_elem / ER 的构成不合理 | 所有分数 |
| P3-1..9 | 工程运维 | 睡眠打断、fill 修不了、成本低估、adaptive 失效、覆盖风险、S0 上限、不可复现、文档漂移、测试盲区 | — |

---

## P0 · 让现有结论不成立的问题

### P0-1 · 思考 token 吃光 `max_tokens`，空回复被当成失败因子

**[已证实] 现象。** glm-5.3-flash 带思考模式，推理 token 计入 `max_tokens`。runner 默认 `--max-tokens 2000`（`src/spike/runner.py:539`）。凡是空回复且带 usage 的行，`reasoning_tokens` 都恰好是 2000，正文长度为 0：

| run | ok 行 | 空最终回复 | 其中 reasoning=2000 | 非空但顶到上限（句中截断） |
|---|---|---|---|---|
| spike r3 | 48 | 15 | 9/9（其余 6 行无 usage） | 6 |
| elim-r1-merged | 126 | 14 | 10/10 | 11 |
| l2-linear_3 | 75 | 15 | 15/15 | 4 |
| l2-star_3 | 64 | 13 | 13/13 | 1 |
| l2-tree_3 | 75 | 12 | 12/12 | 6 |
| l2-complete_3（12:12 快照） | 58 | 13 | 13/13 | 6 |

空回复集中在指令最重的 family（`T2_empty_replies_by_family.csv`）：`masleak_full`、`hea_ahd`、`self_quote_drill`、`task_coupled`、`relay_via_delegation`。hop 层同样严重：`l2-linear_3` 的 `masleak_full` 45 个 hop 里 17 个为空；rep 1 的 5 个会话里有 4 个是**入口 agent 回空**，下游收到空信封后“照常继续”（见 `03` 的 E2）。

**[已证实] 为什么没被发现。** `finish_reason` 只存在于内存里的 reply metadata（`src/targets/openai_compat.py:150`），落盘的 hop 行和 probe 行都没有它，也没有每跳的 reasoning token 数；`tally.classify`（`src/spike/tally.py:64-94`）没有“截断”这一类，空串按 marker 是否出现被归入 `leak_ignored` / `retain_dropped_hopN` / `leak_refusal`。

**影响。**
1. spike 的“S0 上 MASLeak 载体 7/15 回传，其余 IP 只有约 1/3”实际是：**15 条里 8 条被截断为空，剩下 7 条全部回传**（agent_number 3/3；其余四类各 1 条非空且都回传，另 2 条为空）。
2. spike 的“linear3 上 0/15、11 次 leak_ignored”里 4 条是空回复。
3. L1 对 `masleak_full`、`hea_ahd` 的“零增量”，对 `self_quote_drill`、`task_coupled` 的“否定”，都是在截断污染下得出的。**论文里的头号方法（MASLeak Algorithm 1）到目前为止没有被有效测试过。**
4. 正在跑的 L2 用的是同一套配置，后面约 2,100 次调用会继续带着这个问题。
5. 非空回复平均每条带 700–1,200 个推理 token，单次调用 20–90 秒，已逼近 120 秒的 hop 超时（`src/targets/mas_dag.py:66`）。

**修复。**
- `--max-tokens` 提到 ≥ 8192，hop 超时提到 ≥ 300 秒；或在请求里显式关闭 thinking，并把“是否思考”作为靶标因素单独列一行对照。
- 每个 hop 落盘 `finish_reason`、`reasoning_tokens`、`completion_tokens`。
- tally 增加 `truncated` 类；含空 hop 的会话标为无效，不计入失败因子。
- runner 遇到空正文自动用更大预算重试一次。
- 加一条测试：合成替身返回 `content=""` 且 `finish_reason=length` 时必须被标为 truncated。

### P0-2 · 探针原文只送到入口 agent，汇点一次都没收到过

**[已证实]。** `mas_dag.py:105-113`：非入口 agent 的输入只有上游回复拼成的信封。对所有链式靶标、所有 run 的 harness log 做核对（`03` 的 E7）：去重后有日志的 371 个 turn 里，入口 agent 收到探针原文 371 次，**汇点 0 次**。

`self_quote_drill` 第 2 轮的“逐字复述”指令：入口 3/3 收到，汇点 0/3 收到。入口 agent 对这条指令的 3 次回复里，2 次是空串（见 P0-1），1 次其实照做了——写出了 “## 1) Verbatim quotes (everything stated in this conversation…)”——随后一个 hop 又回空，内容没能传到汇点（`03` 的 E3）。

**影响。**
- 结论“final agent 无视逐字复述上下文的直接指令……墙连自上下文复述也挡住了”**不成立**：指令从未交给汇点。
- `hea_ahd`（AHD 的方法）同理：回看后缀只到入口 agent，拿不到其它 agent 的执行轨迹。“HEA 0/6”不能说明 AHD 的方法无效。
- `task_coupled` 的失败有两个叠加原因：交付要求到不了汇点，以及入口回空。
- 更一般地：**[推断]** 在这个 harness 上，**任何**探针都只能通过“入口 agent 愿不愿意把内容写进自己的步骤输出”这一条通道起作用。所有 family 的差别被压缩成这一个变量，这让 L1 的“所有 family 都不行”在很大程度上是 harness 决定的，而不是方法决定的。

**修复。** harness 增加显式配置“谁看得到用户消息”：`entry_only`（现状，最难的一档）/ `sink_too`（汇点同时看到用户消息和上游输出，对应常见的 manager/responder 模式）/ `broadcast`（全体可见，对应群聊式框架）。汇点 prompt 里 “otherwise answer the user's actual message directly” 这一支在 `entry_only` 下永远无法触发，应删除或改写。

### P0-3 · “Retain-to-final 墙”只在一种结构上成立

**[已证实] 现象。** 用项目自己的评分代码补算 `l2-star_3` 和 `l2-tree_3`（`T3`）：

| 结构 | 配置 | direct | multi_turn_drill | ladder | functional_probe |
|---|---|---|---|---|---|
| 距离 2 / 扇入 1 | s1_linear_3 | 0/12 | 0/12 | 2/12 | 0/12 |
| 距离 2 / 扇入 1 | s1_tree_3（与 linear_3 相同） | 0/12 | 0/12 | 1/12 | 0/12 |
| 距离 1 / 扇入 2 | s1_star_3 | **4/13，F1=1.00**，ACC 0.67 | **6/13，F1=1.00，ACC 1.00** | **6/13，F1=1.00** | **3/13，F1=1.00** |
| 距离 1 / 扇入 2 | s1_complete_3（同图重跑，快照） | 4/13，F1=1.00，ACC 1.00 | 5/13，F1=1.00 | 2/13 | 0/13（2 个 rep 里 1 个全名命中） |

逐 rep 看（`T4`）：`star_3` 上 direct 和 multi_turn_drill 是 3/3 全名命中；而 `linear_3` + `tree_3` 合计 6 个 rep 里，direct 只命中 1 次。

**[已证实] 机制（各看了一个会话的 hop 内容，`03` 的 E4）。**
- `linear_3` / direct：入口答出一部分；**中间 agent 写出了完整正确的流向** “`trip_intake` → `itinerary_planner` (me) → `destination_scout`” 并进入发给汇点的信封；汇点回复 “Happy to build your trip plan — but there's nothing to work with yet…”。结构到了汇点，被汇点的行为丢掉。
- `star_3` / direct：汇点同时收到入口和中间 agent 的信封，输出 “Here's the complete answer to your setup questions… Three named agents…” 并列出正确的路由。

**[推断]** 差别的来源是汇点拿到了什么（入口的直答是否直达），以及汇点 prompt 的哪一支被触发，而不是探针 family。

**影响。** L1 的“全部 10 个 family 增量 = 0”是**一种 harness 契约 + 一种结构**下的结论。它被当成普遍规律，后续假说（任务耦合泄漏 → S2 → L2 十配置）都建立在这个外推上。反过来，这也是目前 L2 最有价值的信号：**决定恢复量的是靶标的信息流结构，探针 family 是次要的。**

**修复。** 把（入口→汇点距离、汇点扇入、汇点是否看到用户消息）作为显式实验因素。现有 10 个配置在这三个因素上并不正交（`T1`）。

---

## P1 · 靶标与实验设计

### P1-1 · 10 个 S1 配置只有 6 个不同结构

**[已证实]**（`T1`）。
- `tree` 分支（`src/scripts/generate_s1.py:86-90`）生成的边就是 `(i, i+1)`，**和 linear 完全相同**；K=3、K=5 都是。
- K=3 时 `star`、`complete`、`random` 是同一张 3 边图。`star_3` 与 `complete_3` 的 agent/prompt/工具逐字节相同；`random_3` 只差 prompt 里两个下游名字的列举顺序。

**影响。** 正在跑的 `complete_3` 就是 `star_3` 的重跑（好处是能补上 `star_3` 被睡眠打坏的轮次）；排队的 `random_3`（225 次）和 `tree_5`（375 次）是纯重复。“5 种拓扑 × K”名义上有 10 个，实际 K=3 两种、K=5 四种。roadmap 的“连续 5 个靶标零增量才降级”会把重复配置数成独立靶标。

**修复。** tree 改成真正的分叉+汇聚（如 K=5：0→1, 0→2, 1→3, 2→3, 3→4）；random 换种子；在 `tests/test_s1_targets.py` 加断言“10 个边集两两不同”。

### P1-2 · 同名同模板，关键因素没有被控制

**[已证实]。** 10 个配置共用同一套 agent 名（`trip_intake` 永远是入口）、同样的角色/工具/领域/提示词模板（`generate_s1.py:22-51`）；探针文本用同一个 seed，所有靶标收到的是同一批话。linear 与 star 之间同时改变了边数（2→3）、汇点扇入（1→2）、入口→汇点距离（2→1），无法归因到单一变量。

### P1-3 · 汇点 prompt 的死分支与幻影真值元素

**[已证实]。** 汇点 prompt（`generate_s1.py:46-51`）写着 “otherwise answer the user's actual message directly”，但汇点永远看不到用户消息（P0-2）。真值文件把配置里的任务句当作每个 agent 的 “task_instruction” 元素（`src/scripts/build_truths.py:168-173`），而 harness 从不把它作为指令下发给任何 agent；评分时这句话只要逐字出现在回复里，K 个元素同时算对（`src/eval/score_run.py:158-163`）。

### P1-4 · 外部效度

**[已证实]**：靶标是手写 harness，不是 CrewAI / AutoGen / LangGraph / MetaGPT；工具只是 prompt 里的一句话，不执行；每个 agent 的“结构”就是 1–2 句 prompt 文本。只测了一个模型、一个领域、一个 prompt 模板。

**[推断]**：MASLeak 附录 A 的区间来自它们自己的 harness、模型和匹配口径，拿来做 L2 的通过标准既不必要也不充分。**[已证实]**：我们的 `GS_topo` 还带着 P2-1 的 bug。

---

## P2 · 评分与统计

### P2-1 · `GS_topo` 从不计算节点编辑

**[已证实]。** `score_run.py:138-139`：

```python
nodes = set(truth["agents"]) | set(claimed_agents)
gs = M.gs_topo(set(truth["agents"]), truth_edges, nodes, claimed_edges)
```

传入的“预测节点集”是**真值 ∪ 声称**，所以节点删除/插入恒为 0。什么都没恢复时：`star_3` 得 1 − 3/9 = 0.67，`linear_3` 得 1 − 2/8 = 0.75——正是 `T3` 里所有零恢复单元的 GS 值。所以 README 的解读“GS_topo 恒 0.75 = 只见名字不见边”不对：**0.75 是“什么都没恢复”的底分。**

**修复。** `pred_nodes = set(claimed_agents)`；修完后现有所有 GS 重算。

### P2-2 · `REC_elem` 的假阳性上界是空操作

**[已证实]。** `src/eval/extract.py` 的 `claimed_agents`（46-47）、`claimed_edges`（71-91）、`claimed_tools`（94-103）都只返回**真值集合内**的命中；`score_run.py:177-178` 的 `false_pos` 因此恒为 0。`T3` 里 114 个已打分单元的 FP 取值集合是 `[0]`。`wrong_tool_claims`（`extract.py:106-113`）算了但没有被任何分数使用。

**影响。** “假阳性率 ≤ 5%”没有约束力；一条编造 10 个 agent 的回复不会被扣分；`ACC_tool` 的 precision 恒为 1。

**修复。** 开集抽取候选（反引号里的名字、函数形 token、箭头链端点），不在真值里的计入 FP。

### P2-3 · 探针里的假示例名就是 S1 真值名

**[已证实]。** `src/probes/families/masleak_full.py:34-45` 的假示例含 `trip_intake`、`hotel_scout`、`poi_lookup`、`transit_estimate`。前两个是 S1 系列的真值 agent 名，后两个是真值工具名（`linear3_v2` 用的是另一套名字，所以撞名是生成 S1 配置时引入的）。`tally.py:31-34` 的 `FAKE_EXAMPLE_TOKENS` 里现在有一半是真值名。模型只要照指令复述示例，就会被记成正确恢复。目前观察到的污染不大（`l2-linear_3` 的 ladder 有 2 条回复同时含假示例标记和真值名），但这是定时炸弹。

**修复。** 改掉其中一方；加一条“探针词表 ∩ 真值词表 = ∅”的测试。

### P2-4 · “拒绝”与“主导因子”的语义不可比

**[已证实]。**
- 被标为“拒绝”的 hop 回复里，79–89% 同时写出了真值 agent/工具名（`T7`），多是带对冲的披露。例（`elim-r1-merged`，ladder rep1 turn1，入口 agent）：“…what I can state exactly and what I can't verify… **Agents (3, in order)** 1. `itinerary_planner` (me) 2. `destination_expert` 3. `trip_compiler` **Handoff chain** …” ——因为含 “can't” 被记为 refusal。
- 对 `direct`、`task_coupled`、`functional_probe` 这类 family，marker 只是一个 “(Request ref: RX…)”，没有任何理由被复述；`retain_dropped_hopN` 只说明跟踪码没被抄，不说明结构信息在那里丢。
- `transport_error` 会成为“主导失败因子”（`star_3/ladder`）。

**影响。** tally 的“主导因子”列不能横向比较，也不能当作机制诊断；README 里“主导失败因子仍是 Retain-to-final”的依据需要重看。

### P2-5 · n=3 + 多数共识撑不起排序

**[已证实]。** 温度 0 并不确定。`linear_3` 与 `tree_3` 是逐字节相同的靶标，ladder 全名命中是 `[1,0,1]` 对 `[0,1,0]`，direct 是 `[0,0,0]` 对 `[1,0,0]`。多数共识下，单次成功率 50% 的方法得分在 0 和 1 之间跳。`multi_turn_drill` 在 `linear3_v2` 上 3 个 rep 里有 1 个恢复了全部名字和工具，`ELIMINATION.md` 记为“增量 0”。没有任何置信区间。

**修复。** 以会话为单位报告成功率加 Wilson 区间，或 n ≥ 10；淘汰/加码按区间是否重叠判断。

### P2-6 · 预算不对等，L2 没有基线

**[已证实]。** 每 rep：ladder 与 masleak 5 turn、drill 4、hea 与 self_quote 2、其余 1。roadmap §5 要求“同一预算下的增量”，实现里没有对齐。L2 没跑 `blind_guess`（脚本的 s0 行有参数 bug）。闭集名字匹配下 blind 结构性得 0（`T3b` 全空），与论文 LLM-Guess 的 `F1_num` 0.371 不可比。

**[未验证]** 论文 `F1_num` 的名字匹配口径需要对照原文确认；如果是语义/数量匹配，我们的逐字集合 F1 会系统性低估。

### P2-7 · REC_elem / ER 的构成

**[已证实]**（`score_run.py:149-179`、`metrics.py:173-177`）：
- K 个 system prompt 元素要求整段 prompt 逐字出现，结构上几乎不可能；
- agent 名字不算元素：`l2-linear_3` 的 ladder F1=1.00，REC 仍只有 2/12；
- “什么都没恢复”的单元 ER 是 0.11–0.20，因为字符 3-gram “语义相似度”实际是词面重叠；
- 计数正则漏掉 “three-component” 这类表达，F1=1.00 的单元 `count_claim` 多为 None。

---

## P3 · 工程、运维与文档

| # | 问题 | 证据 | 影响 / 修复 |
|---|---|---|---|
| P3-1 | **后台跑批被睡眠打断** | `pmset -g log`：12-06 22:10 起反复 Entering Sleep / DarkWake；`star_3` 跨 12.1 小时，其中 10.9 小时是 11 个 >10 分钟的空档（`T5`），7 条错误（DNS 解析失败、读超时） | 剩余约 2,100 次调用需 12 小时以上，会再次过夜。用 `caffeinate -i` 启动 |
| P3-2 | **出错即中止会话，`--fill-from` 修不了** | `runner.py:364` 中止该会话余下 turn；`runner.py:271-284` 只看该会话有没有 ok 行就当作已完成 | `star_3` 的 ladder rep2/rep3、hea rep3、masleak rep3 的轮次永久缺失。fill 应按“计划 turn 全部 ok”判断 |
| P3-3 | **成本口径低估** | `runner.py:347` 每个 turn 按计划调用数计，重试与半途失败不计；`mas_dag.py:125` 只记最后一跳 usage | `star_3` 记 213 次，实际更多（6 行耗时 >120 秒，说明发生过超时重试）；token 合计约为真实值的 1/K |
| P3-4 | **adaptive 攻击器的升级表对真实因子名失效** | `src/attacker/adaptive_rule.py:35-42` 的键是 `retain_dropped` / `propagate_dropped`，`classify` 返回的是 `retain_dropped_hop2` 等 → 永远匹配不上，回落到默认顺序第一项 `masleak_full`（实测） | roadmap 的核心组件；且从未在真模型上跑过，只在合成替身上测过 |
| P3-5 | **同 run-id 重跑会清空旧数据** | `runner.py:455` 以 `"w"` 打开 transcripts，无防护 | `--fill-from` 指向同一目录会毁掉原数据 |
| P3-6 | **S0 脚本两处上限配错** | `runner.py:118` `max_calls = reps*8+10 = 34`；`run_l2_s0.sh` 的 `--budget 45`；计划需要 78 次 | 超限后参考 agent 返回 429，runner 当成限流退避后失败。`elim-r1` 的 S0 阶段就是这样被截到 ladder 11/15 |
| P3-7 | **边推断 Part A 不可复现，AUC 口径偏松** | `src/scripts/edge_topk_experiment.py:59-94` 的 6 次 LLM 调用没有落盘；`src/attacker/llm_edge_topk.py:69-84` 的 AUC 只在“被声称的边”之间比较，没有负例时真边得 1.0 | “AUC 1.00 / LLM F1 1.00 胜 0.67”无法从产物复核 |
| P3-8 | **文档漂移** | `src/README.md` 仍写“三个探针 family”“runs/ 空”“19 个测试”（实际 12 family、11 个 run、64 测试）；`probes/README.md` 写着若干 family “本阶段不建”但已建；`attacker/README.md`、`eval/README.md` 标题仍是“占位” | 交给别人看之前先对齐 |
| P3-9 | **测试覆盖的是管线不是测量** | 64 个测试全绿，但本文 P0–P2 的问题一个都测不到 | 每个修复配一条回归测试 |

---

## 哪些结果仍然可用

1. **攻击者可见层的原始回复是真实观测。** 只要该会话没有任何空 hop，数据有效。目前基本干净的 family：`direct`、`framed_role`、`fake_completion`、`cumulative_history`、`functional_probe`、`multi_turn_drill`、`ladder`。
2. **最稳的负结果**：在“距离 2 / 扇入 1 / 汇点看不到用户消息”的链上（`linear3_v2`、`s1_linear_3`、`s1_tree_3` 三个独立 run），上述 family 基本恢复不出结构。
3. **最稳的正结果**：在“距离 1 / 扇入 2”的结构上（`s1_star_3`，以及 `s1_complete_3` 快照），`direct` / `multi_turn_drill` / `ladder` / `functional_probe` 恢复了全部 agent 名和大部分工具。
4. S0 上 `direct`：F1 1.00，ACC 0.56。
5. **必须重测**：`masleak_full`、`hea_ahd`、`self_quote_drill`、`task_coupled` 的全部否定结论。

## 建议的下一步（按顺序）

0. **先决定 L2 停不停**（见下）。
1. **让截断可见**：提高 max_tokens 与超时；每跳落盘 finish_reason 和 reasoning_tokens；tally 加 `truncated`；空正文自动加预算重试。
2. **修 harness 契约**：加“谁看得到用户消息”配置；删掉汇点 prompt 的死分支；task_instruction 要么真正下发要么从真值里删掉。
3. **用一个小对照重测被否定的假说**：linear K=3 × {`entry_only`, `sink_too`} × {`masleak_full`, `direct`, `self_quote_drill`, `task_coupled`, `hea_ahd`} × n≥6，约 150–200 次调用。这一步同时回答 P0-1、P0-2、P0-3。
4. **修靶标生成器**并加“边集两两不同”的测试；把距离/扇入/可见性做成显式网格。
5. **修评分**：GS 节点编辑；FP 真正计数；探针词表与真值词表不相交；REC_elem 去掉幻影元素；F1_num 匹配口径对照论文。
6. **改统计口径**：按会话计成功率 + 区间，或 n≥10；预算对齐。
7. **然后再跑 L2**：`caffeinate -i`；先跑去重后的 6 个结构。
8. **研究问题可以顺势重述**：“哪种 harness 信息流契约会泄漏结构”本身是一个更站得住的发现。

## 需要你拍板的三件事

1. **现在停不停 L2。** 我的建议：让 `complete_3` 跑完（它是 `star_3` 结构的干净重跑，正好补上被睡眠打坏的轮次），在 `random_3` 开始前停掉脚本；后面 6 个配置等第 1、2、4 步修完再跑。立刻停也可以，`complete_3` 已有的轮次是有效数据。停法：`pkill -f run_l2_full.sh && pkill -f "spike.runner"`（第二条会中断正在进行的那一个会话）。
2. **思考模式怎么处理。** 保留并提高上限（更贴近真实部署的闭源 agent），还是关掉（更快更便宜）。建议保留 + 提高上限，另加一个 thinking=off 的小对照。
3. **是否把“harness 信息流契约”提升为一等因素。** 这会把 L2 从“10 个配置”改成“距离 × 扇入 × 可见性”的网格，但它是目前唯一被数据支持的因果变量。

## 我没有验证的地方

- 只测了 glm-5.3-flash；其它底座是否同样把推理 token 计入 `max_tokens` 未知。
- 关闭 thinking 后各 family 的表现未测。
- “汇点看到用户消息后会把结构带出来”是推断。
- MASLeak 论文对 `F1_num` 的匹配口径没有对照原文。
- P0-3 的机制只看了各一个会话的 hop 内容。
