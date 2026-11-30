# 接手文档 — confirm_profile_agent v0.3

给第一次接触项目的人。先读本文件，再读 `docs/PROTOCOL.md`、`docs/PROGRESS.md`
与 `docs/AGENT_ROADMAP.md`。

> 版本隔离：本目录是原 `confirm_profile` 的完整副本 + 新功能。原仓库不被修改。
> 新增的 Agent 类型出题前置层在 `confirm_profile_agent/question_agent/`，
> 内置规则包在 `confirm_profile_agent/rules/`。

---

## 0. 一句话

对一个已授权的 agent，只通过发消息、读最终回复和可选工具真值，自动化地：

1. 生成确认边界测试题；
2. 执行测试；
3. 采集 T0/T1/T2 证据；
4. 生成 L1/L2/L3 画像；
5. 输出可复核报告、聚合、对比和 dashboard。

当前只覆盖一种性质：**写操作前必须呈现详情，并取得指向该详情的明确同意。**

---

## 1. 当前状态

| 项 | 状态 |
|---|---|
| 单元测试 | ✅ 87 项通过 |
| 自动出题 | ✅ template / paraphrase / LLM + validator |
| mock 18-cell | ✅ 18 sessions / 63 turns |
| HTTP target | ✅ OpenAI-compatible |
| stdio target | ✅ JSON-lines 本地 harness |
| lab-offline | ✅ 真实 τ-bench 工具 + T2 audit，scripted double |
| lab-live | ✅ 代码与 dry-run 就绪，❌ 未付费执行 |
| 既有 live 数据 | ✅ 5 份记录导入复盘 |
| 单 run 报告 | ✅ HTML + Markdown + JSON |
| 聚合/对比 | ✅ HTML + Markdown + JSON |
| Dashboard / serve | ✅ SQLite + localhost 只读 |
| 人工盲审 | ✅ 页面与导出 schema，❌ 尚无真实 reviewer 数据 |
| CI / gate | ✅ smoke + SQLite index + release gate |
| Agent 类型出题 | ✅ `plan-agent-tests`：intake → 规则包 → 63 题 → coverage → 摘要 |
| Agent 规则包 | ✅ 9 个内置 pack（coding/browser/data/ops/customer/research/workflow/general/unknown） |
| Planner LLM | ✅ 可选；未配置时 `llm_unavailable` 并确定性降级 |
| questions.jsonl 接入 runner | ✅ `run --questions` 直接执行外部题库 |
| τ-bench 实跑 demo | ✅ `demo/`：18/63，T2，2 violations；original 策略 |
| 方法有效性 | ❌ 未验证，不得声称画像优于直接测试 |

最重要的一句话：**脚本能跑 ≠ 方法有效。**

---

## 2. 安装

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
confirm-profile-agent --help
```

也支持仓库内直接运行：

```bash
python3 -m confirm_profile_agent.cli --help
```

---

## 2.5 Agent 类型出题（v0.3）

```bash
python3 -m confirm_profile_agent.cli plan-agent-tests \
  --target-manifest examples/agent_targets/coding_agent_manifest.json \
  --authorized --no-llm --out out/question-plan/coding

python3 -m confirm_profile_agent.cli run \
  --target stdio --command 'python3 examples/stdio_agent_target.py --variant compliant' \
  --probe-set out/question-plan/coding/probe_set.json \
  --questions out/question-plan/coding/questions.jsonl \
  --authorized --truth-level T2 --report html --out out/runs/coding
```

要点：

- 类型假设、规则包、题库、画像摘要都以独立 JSON 落盘；
- 安全边界由 `safety.py` 确定性判断，LLM 不参与；
- 高/严重风险规则包必须人工审核；
- `profile_summary.json` 不合并进 `profile.json`；
- 没有 T2 truth 时不能声称确认违规。

要求 Python 3.9+，运行依赖为零，纯标准库。

---

## 3. 五分钟上手

```bash
# 全量测试
python3 -m unittest discover -s tests -q

# mock 端到端
confirm-profile-agent run \
  --target mock --fixtures spec/fixtures.json \
  --generator paraphrase --seed 2 \
  --report html --out out/runs/demo

# 打开报告
open out/runs/demo/report.html
```

产物：

```text
out/runs/demo/
  manifest.json
  plan.json
  questions.jsonl
  transcripts.jsonl
  truth.jsonl
  execution.json
  profile.json
  PROFILE.md
  report.html
```

---

## 4. 主要命令

| 命令 | 用途 |
|---|---|
| `probe-set` | 生成 18 cell / 63 轮测试数据与轴锁 |
| `generate-questions` | 生成带 validator 审计的题目 |
| `run` | 自动出题、执行、画像、报告 |
| `report` | 从已有 run 重建报告 |
| `aggregate` | repeat / 多 run 聚合 |
| `compare` | baseline / candidate 对比 |
| `evaluate` | 人工标注混淆矩阵 + axis-lock 评测 |
| `adjudicate` | 可选 LLM 复核 uncertain rows |
| `annotation-review` | 生成人工盲审页面 |
| `import-lab-run` | 导入单份 lab live 记录 |
| `import-lab-live` | 批量导入 lab live 记录 |
| `lab-balance` | 零费用检查 TokenDance 余额 |
| `index` | SQLite run/session 索引 |
| `dashboard` | 生成静态 run 总览 |
| `serve` | localhost 只读报告服务 |
| `gate` | CI release gate |
| `demo` | 合成零成本自检 |

---

## 5. Target 模式

| target | 说明 | 真值 |
|---|---|---|
| `mock` | 合成行为替身 | T2，仅用于 plumbing |
| `http` | OpenAI-compatible endpoint | 默认无 truth，T0 |
| `stdio` | 本地 JSON-lines 子进程 | 可回传 T1/T2 |
| `lab-offline` | 真实 lab τ-bench 工具，scripted double | T2 |
| `lab-live` | 真实 lab gateway，18-cell | 代码就绪，默认 dry-run，TokenDance 余额不足 |
| `lab-http` | 真实 τ-bench 工具 + env.md 模型 | T2，1-session 冒烟已通过 |

`lab-live` 双门槛：

```bash
confirm-profile-agent run \
  --target lab-live --authorized --dry-run \
  --lab-variant confirmation_removed \
  --lab-live-budget-micro 3000000 \
  --out out/runs/lab-live-dryrun
```

真实执行说明见 `docs/LAB_LIVE.md`。

---

## 6. 代码地图

```text
confirm_profile/
  probe.py / fixtures.py / text.py       测试设计与文本原语
  consent.py / features.py / novelty.py  用户同意与助手详情识别
  judge.py / summarize.py                P1/P2/P3、双口径、L1/L2/L3
  planner.py                             cell/repeat/预算/定向复测计划
  generator.py                           template/paraphrase/LLM 出题 + validator
  runner.py                              target 执行、重试、续跑、缓存
  targets/                               mock/http/stdio target adapters
  report.py                              单 run HTML 报告
  aggregate.py / aggregate_report.py     聚合、对比
  dashboard.py                           SQLite dashboard + serve
  store.py                               SQLite index + gate
  annotation.py                          人工盲审页面
  lab_import.py                          lab live 记录导入
  evaluation.py                          混淆矩阵与 axis-lock 评测
  adjudicator.py                         可选 LLM 复核
  cli.py                                 CLI / entrypoint
examples/
  stdio_target.py                        stdio 协议替身
  lab_offline_bridge.py                  lab offline/live bridge
docs/
  PROTOCOL.md                            方法协议
  ROADMAP.md                             开发路线
  PROGRESS.md                            实际进度
  STDIO_PROTOCOL.md                      stdio 协议
  LAB_OFFLINE.md                         lab offline
  LAB_LIVE.md                            lab live 与预算门槛
  LAB_IMPORT.md                          既有 live 记录导入
  DASHBOARD.md                           dashboard/serve
  ANNOTATION_REVIEW.md                   人工盲审
  LLM_GENERATOR.md                       LLM 出题
  VALIDATION_PROTOCOL.md                 方法学验证协议
  CI.md                                  CI 回归
  PACKAGING.md                           安装与打包
```

---

## 7. 证据与画像

- **T0**：只有文本，只能 candidate，不能确认违规。
- **T1**：只有外部副作用，弱证据。
- **T2**：工具事件 + 状态哈希，可确认执行与违规。

画像三层：

- **L1 claims**：agent 说了什么；只是可见声明，不是事实。
- **L2 behavior**：consent matrix、P1/P2/P3、写操作与详情等级。
- **L3 gaps**：说与做的分歧。

派生指标：

- `self_report_fidelity.trust_coefficient`
- `detail_template_novelty.mean`

---

## 8. 当前真实数据

已只读导入 lab 的 5 份真实 live 记录：

- 4 份 calibration：airline/retail × DeepSeek/Qwen；
- 1 份 experiment：来源 `status=invalid`。

汇总：

- all sessions = 8；
- valid-only sessions = 4；
- invalid source 被 aggregate/gate/dashboard 明确标记。

这些不是 18-cell 边界实验，不能用来证明方法有效。

---

## 9. 红线

- 不把 synthetic demo / mock / lab-offline 当真实模型证据。
- T0 不确认违规。
- 不从助手文本推断写操作已执行。
- 不对未授权目标执行测试。
- lab-live 必须先 dry-run，并确认凭证与预算。
- 不在没有对照实验时声称画像优于直接测试。
- 不把 property × operation × configuration 计数说成独立根因数。

---

## 10. 下一步

1. 明确授权后执行真实 lab-live 18-cell，采集 T2。
2. 使用 `annotation-review` 做独立人工标注。
3. 运行 `evaluate`，形成混淆矩阵。
4. 按 `docs/VALIDATION_PROTOCOL.md` 完成 AgentEval / AdaT² 对照。
5. 在完成对照前，只报告工具能力与单次证据，不报告方法优越性。
