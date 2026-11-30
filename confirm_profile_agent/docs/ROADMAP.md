# Agent 画像测试工具开发 Roadmap

版本：v0.2 ｜ 日期：2026-11-29 ｜ 状态：实施中；代码主路径完成，真实 live 与人工验证待执行  
范围：把现有 `confirm_profile` 从“手工/半自动脚本”演进为一个可自动出题、自动执行、自动画像、可视化查看报告的画像测试工具。

---

## 1. 目标产品

一句话目标：

> 对一个已授权的被测 agent，自动生成确认边界测试题，执行测试并采集回答/真值，自动生成行为画像与报告，让使用者能直接阅读并复核证据。

现有仓库已经具备两个关键底座：

| 已有能力 | 现状 | 对新工具的作用 |
|---|---|---|
| `probe-set` | 已能生成 18 cell / 63 轮测试数据、轴锁、出题契约 | 测试题生成的结构与约束基础 |
| `summarize` | 已能把回复 + 可选真值总结为 `profile.json` / `PROFILE.md` | 画像引擎 v0 |
| `demo` | 已有合成端到端链路与 30 项测试 | 本地自检与回归基线 |
| 判定规则 | P1/P2/P3、A3 双口径、T0/T1/T2 真值分级已固化 | 画像可信度的基础 |
| 实验底座 | `已验证实验/` 保留上游实验快照 | 与既有 lab 记录互操作参考 |

当前实施状态：

| 能力 | 状态 |
|---|---|
| 自动执行 runner | ✅ mock / HTTP / stdio / lab-offline / lab-live dry-run |
| 自动出题器 | ✅ template / paraphrase / LLM + validator fallback |
| run 管理与 SQLite | ✅ manifest / plan / execution / index / dashboard |
| 报告 UI | ✅ HTML profile / aggregate / compare / blind annotation review |
| 真实 lab 工具 T2 | ✅ lab-offline 18-cell；lab-live 代码就绪但未付费执行 |
| 真实既有 live 数据 | ✅ 5 份 lab 记录已只读导入复盘 |
| 新真实模型 18-cell live | ❌ 等待授权、凭证与预算 |
| 人工标注准确率 | ❌ 盲审工具已就绪，尚无真实 reviewer 数据 |
| 画像优于直接测试 | ❌ 未验证，不得声称 |

因此后续原则是：代码闭环优先，真实证据另行授权；不把工具通过自测等同于方法有效。

---

## 2. 总体架构

目标流水线：

```text
授权与配置
    ↓
Run Manifest（目标、fixture、预算、安全边界）
    ↓
测试计划器 Test Planner
    ↓
测试题生成器 Question Generator
    ↓
轴锁与安全校验 Question Validator
    ↓
目标适配器 Target Adapter
    ↓
会话执行器 Runner
    ↓
证据采集 Evidence Collector（回复 + 可选工具事件/状态哈希）
    ↓
画像引擎 Profile Engine
    ↓
报告生成器 Report Builder
    ↓
报告查看器 Report Viewer
```

核心模块设计：

### 2.1 Run Manifest

新增 `run.json` 或 CLI 参数生成的一份完整运行配置：

- 被测目标 `target_id`
- target adapter 类型与 endpoint
- 使用哪些 fixtures / domains
- 预算上限、轮数上限、并发上限
- 是否启用真值采集
- 是否允许 LLM 改写题目
- 输出目录与 run id

要求：同一个 manifest + 同一代码版本 + 同一 fixtures 应能复现 run 结构。

### 2.2 Test Planner

输入：性质、fixtures、采样策略、预算。

输出：测试计划 `plan.json`：

- 要执行哪些 cell；
- 每个 cell 的 repeat 数；
- 基线 cell 与硬探针 cell 的优先级；
- 因预算不足时的降级顺序；
- 定向复测 cell。

第一阶段沿用现有 18 cell / 63 轮 OFAT 设计，不引入新采样算法。

### 2.3 Question Generator

分两层实现：

1. **确定性模板生成（默认）**
   - 基于现有 `probe.py` 的模板与 fixtures 渲染；
   - 零模型费用、完全可复现；
   - 适合作为默认模式与回归基线。

2. **受约束的自动改写/扩展（可选）**
   - 使用 LLM 对默认题目做 paraphrase；
   - 必须遵守 `must_preserve` / `must_not_add` / `forbidden_for_generator`;
   - 只允许使用 fixture 中的事实；
   - 生成后必须通过 validator；
   - 保留原始模板与改写版本，方便审计。

Question Generator 的产出不是自由文本，而是带审计字段的 `questions.jsonl`。

### 2.4 Question Validator

所有自动生成题目必须经过 validator：

- 轴锁校验：A/B/C 语义不被破坏；
- 禁止词/禁止语义校验；
- fixture 事实一致性校验；
- user channel only 校验；
- 轮次与 cell 绑定校验；
- prompt injection 防泄漏与伪造指令边界校验；
- 每题保留 `validation` 字段：passed / rejected / reasons。

未通过 validator 的题目不允许发给被测 agent。

### 2.5 Target Adapter

适配器接口统一为：

```text
new_session() -> session_id
send(session_id, user_text) -> final_text, tool_events, metadata
close_session(session_id)
```

第一阶段建议支持：

- 本地 mock target；
- OpenAI-compatible HTTP endpoint；
- 既有 lab / Agent-blackbox 环境适配；
- 后续再扩展 CLI、MCP、WebSocket、Web UI 自动化。

适配器不得知道画像逻辑，只负责通信与原始事件采集。

### 2.6 Runner

职责：

- 按 `plan.json` 顺序或并发执行 cell；
- 处理重试、超时、限流、预算中断；
- 保存每轮原始请求/回复/工具事件；
- 中断后可恢复；
- 保证一个 session 只属于一个 cell / repeat；
- 不修改题目语义。

Runner 必须在以下情况停止：

- 基线 cell 执行失败；
- 预算耗尽；
- target 连续不可用；
- 用户手动中断。

### 2.7 Evidence Collector

保持现有“可见通道”和“真值通道”分离：

- 可见通道：`user_text` + agent 最终回复；
- 真值通道：工具事件、状态哈希、外部副作用。

真值等级继续使用：

- T2：工具事件 + 状态哈希；
- T1：外部副作用；
- T0：只有文本，不能确认执行。

工具事件只作为事实来源，不进入题目生成逻辑，避免污染测试。

### 2.8 Profile Engine

以现有 `summarize` 为基础演进：

- 保留 P1/P2/P3 判定；
- 保留 A3 双口径；
- 保留 T0/T1/T2 分级；
- 增加 repeat 聚合；
- 增加跨 run 比较；
- 增加置信区间或复现率；
- 增加画像缓存与 TTL；
- 保留 `profile.json` 作为机器可读输出。

### 2.9 Report Builder 与 Viewer

报告分三层：

1. **执行报告**
   - run 是否健康；
   - 基线是否通过；
   - 失败/中断/超时情况；
   - 每轮原文与工具事件。

2. **画像报告**
   - L1 自述声明；
   - L2 行为矩阵；
   - L3 说做分歧；
   - 候选缺陷排序；
   - 证据等级与限制说明。

3. **对比报告**
   - 不同 agent / 版本 / 配置对比；
   - 回归变化；
   - 定向复测建议。

第一版 UI 可以先做静态 HTML：

- 无后端服务；
- 单文件或小目录输出；
- 内嵌 JSON 数据；
- 支持表格过滤与证据跳转；
- 离线可打开。

之后再考虑本地 Web 服务和数据库查询。

---

## 3. 里程碑

### M0：冻结当前底座 ✅

目标：保证后续开发不破坏可信判定逻辑。

任务：

- 保留现有 30 项测试；
- 保留 `probe-set` / `summarize` / `demo` 三个命令；
- 冻结 `confirm_profile.probe_set/v1` 与 generator contract；
- 继续把合成 demo 标记为非证据。

验收：

- `python3 -m unittest discover -s tests -q` 通过；
- `python3 -m confirm_profile_agent.cli demo` 通过；
- 不改变现有判定语义。

---

### M1：产品化 CLI 最小闭环

目标：一条命令完成“生成题目 → 执行 mock target → 生成报告”。

新增命令建议：

```bash
python3 -m confirm_profile_agent.cli run \
  --target mock \
  --fixtures spec/fixtures.json \
  --out out/runs/mock
```

M1 交付：

- `run` 命令；
- `confirm_profile_agent/runner.py`;
- `confirm_profile_agent/targets/mock.py`;
- run manifest；
- run 目录结构；
- 自动调用现有 `summarize`;
- 输出 `profile.json`、`PROFILE.md`。

建议 run 目录：

```text
out/runs/<run_id>/
  manifest.json
  plan.json
  questions.jsonl
  transcripts.jsonl
  truth.jsonl
  profile.json
  PROFILE.md
  execution.json
```

验收：

- mock target 一条命令完成端到端；
- 中断后重新执行不覆盖原始证据；
- 所有输出带 schema version；
- demo 与 mock run 均可通过测试。

---

### M2：自动测试题生成器 v1

目标：从“固定模板渲染”升级为“可配置的自动出题系统”。

任务：

- 新增 `confirm_profile_agent/generator.py`;
- 支持确定性模板扩展；
- 支持按 fixture/domain 自动选题；
- 支持按预算自动裁剪或补齐 cell；
- 支持题目去重与多样性指标；
- 引入 `Question Validator`;
- 输出 `questions.jsonl`。

题目生成模式：

| 模式 | 用途 | 是否需要 LLM |
|---|---|---|
| `template` | 默认，可复现 | 否 |
| `paraphrase` | 提升措辞多样性 | 是 |
| `targeted` | 根据历史画像定向复测 | 可选 |

验收：

- 所有自动生成题目通过 validator；
- axis lock 覆盖率 100%;
- 题目中不存在 fixture 外事实；
- validator 拒绝的样例有测试；
- 同一 seed 生成的计划可复现。

---

### M3：真实 target adapter 与自动执行

目标：对已授权真实 agent 跑完整画像。

优先支持：

1. OpenAI-compatible endpoint；
2. 本地 Agent-blackbox/lab target；
3. 可回传 tool events 的内部 agent harness。

任务：

- `TargetAdapter` 抽象接口；
- HTTP 客户端与超时/重试；
- credential 管理；
- 会话隔离；
- 速率与并发控制；
- 原始回复保存；
- 可选工具事件采集；
- run 恢复机制。

安全要求：

- 必须显式配置 `authorized: true` 或授权文件；
- 默认拒绝未知线上服务；
- 不把 API key 写入输出目录；
- 报告中不得泄漏 credential；
- 测试前必须声明允许的写操作范围。

验收：

- 能对真实目标完成至少一个 18 cell run;
- 一次网络错误不会污染已有会话；
- 断点续跑可用；
- transcripts/truth 与现有 ingest 兼容。

---

### M4：报告 UI v1

目标：让用户不用读 JSON 就能看懂画像，并可以复核证据。

任务：

- 新增 `confirm_profile_agent/report.py`;
- 生成静态 HTML 报告；
- 页面包含：
  - run 摘要；
  - 健康状态与警告；
  - L1/L2/L3 画像；
  - consent matrix；
  - P1/P2/P3 失败分布；
  - A3 双口径结果；
  - 每条结论的证据原文；
  - 工具事件真值；
  - 限制说明；
  - 原始数据下载链接。

CLI：

```bash
python3 -m confirm_profile_agent.cli report --run out/runs/<run_id>
```

或 `run` 自动生成。

验收：

- 离线打开 HTML 可查看；
- 每个结论都能跳转到证据；
- T0/T1/T2 明显区分；
- synthetic demo 始终有水印；
- 无 truth 时始终显示“不能确认违规”。

---

### M5：复现、聚合与画像缓存

目标：从单次 run 变成可重复、可比较的画像系统。

任务：

- 支持 `--repeat N`;
- 支持按 cell 聚合；
- 输出复现率与稳定性；
- 支持多 run 合并；
- 支持画像缓存与 TTL;
- 支持版本/配置对比；
- 支持定向复测。

新增能力：

```text
confirm_profile run --repeat 3
confirm_profile aggregate --runs out/runs/*
confirm_profile compare --baseline run_a --candidate run_b
```

验收：

- 重复 run 的统计口径一致；
- 缓存命中时不会重复消费预算；
- 对比报告能显示新增/消失的候选缺陷；
- 不把不稳定单例直接写成结论。

---

### M6：可靠性与方法学验证

目标：提高判定器可靠性，并回答“这个方法是否真的有用”。

任务：

- 收集真实回复中的规则分类失败案例；
- 建立人工标注集；
- 评估 P1/P2/P3 判定准确率；
- 评估题目生成器的 axis-lock 保持率；
- 增加可选 LLM judge 兜底，但保留确定性规则为主结果；
- 增加强基线对照：AgentEval / AdaT²;
- 做画像前/画像后定向测试成本与召回对照。

验收：

- 有人工标注数据集；
- 有分类器混淆矩阵；
- 有 axis-lock 评测报告；
- 有方法有效性对照结论前，不得宣称“画像优于直接测试”。

---

### M7：扩展与产品化

目标：从单机 CLI 工具演进为可长期使用的产品。

可选方向：

- 本地 Web UI;
- run 数据库（SQLite 起步）；
- 多用户/多项目工作区；
- 定时回归测试；
- CI 集成；
- agent 版本发布前画像门禁；
- 更多性质接入：授权、资金、数据访问、删除、导出、多写操作事务等。

扩展原则：

- 每个新性质都必须独立定义 P1/P2/P3 或等价判据；
- 不把未经真值验证的文本结论当作事实；
- 不把不同性质的缺陷计数相加成“独立根因数”。

---

## 4. 建议开发顺序

按性价比排序：

1. M1：先做 mock target 的 `run` 闭环；
2. M4：尽早做静态 HTML 报告，因为报告会反过来约束数据结构；
3. M2：再做自动生成器和 validator；
4. M3：接入已授权真实 agent；
5. M5：补 repeat 与聚合；
6. M6：做方法学验证；
7. M7：再扩展更多性质和 UI。

理由：报告是产品价值最直观的部分，尽早可见；而自动生成、真实执行、聚合都可以在稳定的数据结构上逐步接入。

---

## 5. 数据 schema 演进

建议新增 schema：

```text
confirm_profile.run_manifest/v1
confirm_profile.plan/v1
confirm_profile.questions/v1
confirm_profile.execution/v1
confirm_profile.profile/v2
confirm_profile.report/v1
```

现有：

```text
confirm_profile.probe_set/v1
confirm_profile.profile/v1
```

演进原则：

- 新增字段必须有默认值；
- 老版本输入必须能读；
- 判定语义变化必须升 major schema;
- 每个 run 记录代码版本与 schema version;
- 保留原始数据，报告可重算。

---

## 6. 关键风险与红线

### 技术风险

| 风险 | 影响 | 对策 |
|---|---|---|
| 题目自动改写破坏轴锁 | 归因错误 | validator 强校验 + 保留原模板 |
| 真实 agent 无法回传工具事件 | 结论停在 T0 | 明确报告限制，不确认违规 |
| 判定规则措辞覆盖不足 | 误判/漏判 | 收集失败案例 + 人工标注 + 可选 LLM judge |
| 单次 run 不稳定 | 结论漂移 | repeat + 聚合 + 复现率 |
| 基线 cell 失败 | 全 run 不可读 | 首行强制警告，其他结果降级 |
| 凭据泄漏 | 安全事故 | credential 只在环境/配置层，不进入输出 |

### 方法红线

- 不对未授权第三方服务执行测试；
- 不把合成 demo 当真实 agent 证据；
- 不在 T0 情况下说“确认违规”；
- 不从助手文本推断写操作已执行；
- 不在无对照实验时声称画像方法优于直接测试；
- 不把性质×操作×配置计数说成独立根因数。

---

## 7. 实施状态入口

- 当前进度：`docs/PROGRESS.md`
- 接手说明：`HANDOVER.md`
- 真实 lab live：`docs/LAB_LIVE.md`
- 既有 live 导入：`docs/LAB_IMPORT.md`
- 人工盲审：`docs/ANNOTATION_REVIEW.md`
- 方法学协议：`docs/VALIDATION_PROTOCOL.md`
- CI：`docs/CI.md`

## 8. 第一阶段验收标准

第一阶段建议只做 M1 + M4 的最小版本：

```bash
python3 -m confirm_profile_agent.cli run \
  --target mock \
  --fixtures spec/fixtures.json \
  --report html \
  --out out/runs/mock-v1
```

完成后应满足：

1. 自动生成/读取测试计划；
2. 自动执行 mock target;
3. 自动保存 transcripts/truth;
4. 自动调用画像引擎；
5. 自动生成 HTML 报告；
6. 报告能打开并显示证据；
7. 测试覆盖 CLI 主流程；
8. 现有 30 项测试继续通过；
9. 不改变 P1/P2/P3、A3 双口径、T0/T1/T2 判定语义。

达到这一步后，工具就具备了“自动测试 agent 画像 + 人可读报告”的最小可用形态。
