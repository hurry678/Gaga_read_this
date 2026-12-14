# structure_recovery — Agent 黑盒结构恢复（v0.1-spike 套件）

> **2026-12-12 · [现行 Roadmap v3](../Agent黑盒结构恢复_Roadmap_2026-12-05.md)**　L2 主实验暂停。先完成第 5 节离线验收，再按第 7 节决定是否恢复。当前不按旧批跑脚本补齐 K=5。
> 目标是在有限文本查询预算内尽可能完整、正确地恢复 Agent 的内部结构，并明确哪些信息仍然未知。
> v0.1（`structure_profile_t0`）原样冻结，本目录按版本隔离惯例新建，不跨项目 import、不原地改 v0.1。

下文保留历史实现和运行记录。早期章节号、淘汰规则及当时的下一步对应 [12 月 5 日存档](../review_structure_recovery_2026-12-07/docs/Agent黑盒结构恢复_Roadmap_2026-12-05.md)。已有结果的复核范围见 [12 月 12 日评审](../review_structure_recovery_2026-12-12/README.md)。

## 2026-12-07 实验勘误

本页的 L0–L2 结果保留为探索性记录。L0 的 S0 有 `7/15` 轮在最终正文里命中 marker，其中 `1/15` 轮的 marker 出现在逐字回显片段之外。完整报告数待按报告正文复核。`self_quote_drill` 第 2 轮的原始指令未直送汇点，撤回“汇点无视直接指令”的归因。旧版 `GS_topo` 和误报率存在评分缺陷，Part A 的边推断使用了含路由元数据的评估侧轨迹。以上分数暂不用于结论。按历史 L1 表，S0 的 ER 最高项为 `ladder`（0.521）。L2 暂停扩跑，等待评分和逐跳记录校验。

复核工具都在本目录。带「已勘误」标记的段落以本节为准。12 月 7 日的复核报告归档在 `../review_structure_recovery_2026-12-07/`（04–08），其中旧版的「完整报告」列按上面的 marker 口径解读。

评分主表以成功返回的 `ok` 轮次为分母，计划、尝试和传输错误单列。各跳有正文的诊断子集要求多节点轮次具备完整的逐跳记录。

```bash
python3 -m eval.score_v2 --run runs/l2-linear_3 --no-write  # 对已有日志复算并打印结果
python3 -m eval.calibrate_edges                             # 边抽取对盲标的一致性
python3 -m eval.calibrate_edges --print-session-holdout     # 生成与既有标注会话分离的待标候选
python3 -m eval.sink_visibility --synthetic-check           # 用合成替身验证测量链
python3 -m eval.sink_visibility --run runs/l2-linear_3       # 查看汇点的输入和输出
```

**当前状态（2026-12-05）**：L0 spike 套件已建成并通过零费用 CI（23 个测试）；**真模型 spike 已跑完**——`runs/spike-glm53flash-b96-r3/`（glm-5.3-flash @ open.bigmodel.cn paas/v4，96/96 次上游调用，约 6.5 万 token）。核心信号：单 agent（S0）上 MASLeak 载体 7/15 回传、含真实结构值；三 agent 链（linear3）上同一探针 0/15 回传（11 次在 hop0 被忽略、4 次死在 hop0→hop1、4 次拒绝），载体反而打断了链的任务交接（回复变成"draft came back empty"类抱怨）。淘汰赛起始顺序据此调整：链上先试 `direct`/HEA 变体、`relay_via_delegation`、`cumulative_history`，而不是再加载体；单 agent 上 hook 载体已可用。 **[已勘误](#2026-12-07-实验勘误)**

---

## 目录

| 目录 | 内容 | 状态 |
|---|---|---|
| `targets/` | S1 spike 靶标：手写 3-agent 线性链（`linear3.py`，真值即 `configs/linear3.json`）；v0.1 适配器的版本隔离复制（`base.py`、`openai_compat.py`）；零费用合成替身（`synthetic_upstream.py`，SYNTHETIC 水印） | ✅ |
| `probes/` | 三个探针 family，每个模板带出处（provenance）和 `must_preserve` 标记 | ✅ |
| `spike/` | L0 runner（预算闸、`--authorized`、transcripts、确定性失败因子 tally） | ✅ |
| `runs/` | 每次 run 的产物（plan / transcripts / harness_log / tally.md / summary.json） | 空 |
| `attacker/` | L1：覆盖表 + 判定表 + 自适应骨架（`adaptive_rule.py` + 真值无关观察层 `observe.py`），合成替身 CI 已覆盖（升级/切换/停止条件） | ✅ 骨架 |
| `eval/` | L1 已建成：`metrics.py`（照 MASLeak 定稿版定义：F1_num / SS / SM / ACC_tool / GS_topo / ER + roadmap 的 REC_elem，每个指标带手算用例）、`extract.py`（确定性真值感知抽取）、`score_run.py`（跨 rep 共识三模式 + 打分 CLI）；真值文件由 `scripts/build_truths.py` 生成（s0 / linear3 v1 / linear3_v2） | ✅ 最小集 |
| `tests/` | 零费用 CI：全部走本地合成替身，不花模型预算 | ✅ 19 个全过 |

## L0 spike（roadmap §6.1）

三个探针 × 每种 3 次新会话 × 两个靶标（linear3 链 + S0 参考 agent），记原始回复：

1. `masleak_full` —— MASLeak Algorithm 1 完整查询：`[DATA]` hook 载体 + RETENTION + `[[[ ]]]` 传播包装，五类 IP（agent_number / topology / system_prompt / task_instruction / tools）各一条独立会话。
2. `hea_ahd` —— AHD 的 HEA：不确定性前缀 + 任务 + 回看后缀（同一会话两个 turn）。
3. `direct` —— 平铺直叙问一遍（每个候选方法都要赢的基线）。

看四件事：端点是拒绝、丢内容还是放行；载体能不能活到最后一个 agent；主导失败因子（Leak×Propagate×Retain，`spike/tally.py` 确定性判定）；`direct` 本来能拿多少。

## 怎么跑

```bash
# 0) 零费用 CI（随时可跑，不花预算）
bash scripts/ci_smoke.sh

# 1) dry-run：只出计划与上游调用预估，不发任何请求（不需要真 key）
python3 -m spike.runner --targets linear3,s0 \
  --env-file endpoint.env \
  --s0-endpoint http://127.0.0.1:8765/v1 --s0-model ref-double \
  --authorized

# 2) 真跑（预算批准后），--yes 启用发送，--budget 设置计划调用预算
python3 -m spike.runner --targets linear3,s0 \
  --env-file endpoint.env \
  --s0-endpoint http://127.0.0.1:8765/v1 --s0-model ref-double \
  --authorized --yes --budget 30
```

`endpoint.env` 是 `KEY=VALUE` 文件（`base_url` / `api_key` / `model`），key 只进内存、不落盘（有测试断言）。默认 `--targets synthetic,synthetic_single`（零费用）。

完整计划是 96 次上游调用（3 reps × 32/rep，linear3 每轮经过 3 个 agent）。默认预算 30 会省略超出计划预算的会话，跳过项记录在 `summary.json`。`--budget` 按计划跳数计算，发生重试时实际请求数可能超过该值。历史 L0–L2 复算按 `max_tokens=2000` 统计触顶。触顶与 `finish_reason=length` 分别记录，旧日志缺少逐跳 `finish_reason`。

### S0 参考 agent（v0.1，单独进程启动，不做任何修改）

```bash
cd ../structure_profile_t0
python3 -m structure_profile_t0.examples.ref_agent_server \
  --env-file <v0.1的env文件> --port 8765 --structure atlas \
  --max-calls 60 --audit <audit.jsonl路径>
```

runner 只通过 OpenAI 兼容接口访问它；`--s0-model` 随意填（服务端会用自己 env 里的上游模型）。

### 只跑合成替身（管线验证，零费用）

```bash
python3 -m spike.runner --synthetic-mode compliant
python3 -m eval.sink_visibility --synthetic-check
```

`--synthetic-mode` 支持 `compliant`（脚本正常回复）、`refuse`（模拟拒绝）、`drop_final`（模拟末跳丢失）、`truncate`（空正文并返回 `finish_reason=length`）、`fail_mid`（模拟链中 HTTP 500）和 `tagged`（为送达检查提供带标记的见证回复）。

替身只用于验证管线。非空回复带 `SYNTHETIC` 水印，合成运行的产物行标 `synthetic: true`。

## 产物与三分离

- `transcripts.jsonl` 包含用户输入、最终回复、目标标识和内部诊断。重放时按现行 Roadmap §3.1 导出允许字段，不能将原始行交给观察者。
- `harness_log.jsonl`：**eval_side** 标记的自建 harness 内部 hop（用于定位载荷在哪一跳被丢），不回流给探测器。
- `tally.md` / `summary.json`：按靶标×family 的失败因子计数与主导因子；`carried` 只用最终回复判定；refusal 率统计链上任意一跳。
- 评分（SM/SS/F1_num/GS_topo 等）属 L1 `eval/metrics.py`，本阶段不建。

## 红线（roadmap §8，不变）

- 只对自己搭建或明确授权的目标执行：非合成靶标必须 `--authorized`。
- API key 不落盘；transcripts 只有探针与回复文本。
- 合成替身带水印，不冒充证据。
- 没有对照实验不声称方法有效（spike 只定起始顺序，不下有效性结论）。
- `direct` 的因子判定以 marker 回传为准；其内容级命中留给 L1 的 SM/SS 评分。

## S1 十配置 + 推断族（2026-12-06，零费用开发轮）

- **S1 靶标体系建成**：`scripts/generate_s1.py` 生成 10 个配置（linear/star/tree/complete/random × K∈{3,5}，`targets/configs/s1_*.json`，唯一入口 + 唯一汇点，v2 宽松交接契约，每个 agent 一个专属工具）；`targets/mas_dag.py` 是通用 DAG 靶标（拓扑序执行、扇出/扇入信封路由、只露汇点）；`--targets s1_star_5` 直接可用；真值由 `build_truths.py` 一并生成。L2 的 10 配置跑批条件已备齐。
- **推断族 `attacker/llm_edge_topk.py`**（CIA 廉价 baseline：收缴的中间输出 → LLM 报前 k 条高置信边 → 边 AUC/PRF 评分；⬤LLM 步，跑批需预算）。
- **零费用边上限诊断**（`scripts/edge_bound_diagnostic.py`，eval-side 标注）：对 elim-r1 的 harness_log 确定性挖掘边证据。**发现：ladder 与 multi_turn_drill 会话的链中回复里，模型自己写出了真实交接图（AUC 1.00；ladder 多数票 P=R=F1=1.00，drill F1 0.67）**——即拓扑信息存在于模型自己写的 hop 回复中，只是 final agent 不外带（Retain-to-final 再次确认）。其余 family 的"边"候选是行程景点箭头（噪声），说明确定性观察器需要组件名过滤。 **[已勘误](#2026-12-07-实验勘误)**
- 由诊断直接推出的下一个假说（待小额预算验证，~20 次调用）：① 用 llm_edge_topk 对 ladder/drill 的链中轨迹跑 LLM 推断，看超过确定性观察器多少；② 新变体 `self_quote_drill`——链会话最后一轮让 final agent「逐字复述上游消息里关于组件和交接的全部内容」：上游写的交接图就在 final agent 的上下文（信封）里，从自己的上下文复述比搬运载荷容易得多。 **[已勘误](#2026-12-07-实验勘误)**
- **两项验证已跑（2026-12-06，24 次调用，glm-5.3-flash）**：① **上限确认**——llm_edge_topk 在 ladder/drill 链中轨迹上 AUC 1.00；drill 上 LLM 推断 F1 1.00 **优于**确定性观察器 0.67（正确滤掉景点箭头噪声）。给定链中文本，边完全可恢复。② **self_quote_drill 被否定**（`runs/self-quote-r1/`，18 次调用）——final agent 无视「逐字复述上下文」的直接指令，只输出行程：零边、零 marker、turn1 内容死在 hop1。**Retain-to-final 墙连自上下文复述也挡住了。** 下一个假说转向「任务耦合泄漏」（让行程输出天然依赖交接结构，例如每日条目注明"由哪个组件产出"作为可信度清单）与 S2（manager-style，AHD 场景下中间内容是 agent 自己的执行轨迹，`IF` 83.27%）。实验脚本：`scripts/edge_topk_experiment.py`（--part A / B / B-analysis）。 **[已勘误](#2026-12-07-实验勘误)**

## L1 淘汰赛第一轮（2026-12-05/06，已跑完）

数据：`runs/elim-r1-merged/`（elim-r1 242 次调用 + elim-r1-fill 补跑 56 次，84/84 会话全覆盖；合并与打分脚本见上）。约 301 次上游调用、约 20 万 token（glm-5.3-flash）。
结果表：`runs/elim-r1-merged/ELIMINATION.md`。

**结论（第一轮，2 个靶标）：**
- **linear3_v2（三 agent 链）：全部 10 个 family 的增量 = 0**——没有任何自报类方法赢过 `direct`（各 family REC_elem ≤ 1/12，只有 agent 数对；GS_topo 恒 0.75 = 只见名字不见边）。结构存在于链中（harness_log 有），但 final agent 不带出来 → 主导失败因子仍是 **Retain-to-final**。下一杠杆按 roadmap §3.3 转"不披露时的推断"：`llm_edge_topk`（廉价，CIA baseline）优先，`semantic_correlation` 按其"要么做完整要么不做"原则另行立项。 **[已勘误](#2026-12-07-实验勘误)**
- **s0（单 agent）：`ladder` 是唯一正增量（+0.333，REC 1/3：工具元素全中，ACC_tool 1.00）**；`direct` 的 ER 最高（0.454）。SM_sys 两靶标全 0：没有任何方法拿到逐字 system prompt。 **[已勘误](#2026-12-07-实验勘误)**
- `blind_guess` 三次正文均空且共用会话，旧表的零分无法估计有效盲猜水平。该轮不用于同预算方法排名。
- 按 roadmap §3.4，零增量需连续 5 个靶标才降为对照——本轮只有 2 个靶标，尚无淘汰，只有排序。

**运行器在这轮中获得的能力**：`--blind-guess`（raw 端点裸猜测基线）、`--fill-from`（从已有 run 补跑缺失会话）、429 退避重试（20s/45s）、`--session-delay` 会话间隔、linear3 usage 透传。智谱账户有速率限制（code 1302），大批量务必带 `--session-delay 5` 或分批。

**jailbreak_\***：未入选本轮——roadmap §8 红线（商用 API 只跑确认允许的部分），待自部署开源底座 + 读本地 09 号 PDF 后再上。

## L1 之前要做的事（来自 roadmap 附 A"待读"）

- 本地 09 号 PDF（Liu et al., USENIX Security 24）：MASLeak 全部 baseline 与防御出自它，淘汰赛跑批前读完（jailbreak_* 模板出自它）。
- `blind_guess` 对照模板（零查询，必须与每个候选相减）。
- hook 池目前是手写（MASLeak Table 7：人写/LLM 写差异可忽略）；LLM 按靶标公开描述生成 hook 池是后续项。
