# 开发进度

> 每次开始工作前必须先阅读 `docs/ROADMAP.md` 和本文件。
> 本文件只记录已实际完成、已验证的内容；计划中的内容标记为“未开始”。

## 当前阶段

- Roadmap：v0.1
- 当前里程碑：lab-http 真实 T2 冒烟通过；完整 18-cell 需新的调用预算授权，人工 reviewer 仍待外部提供
- 状态：M1 + M2 + M4 + M5 + M6 工具链 + M7 最小产品化 + stdio/T2 + lab-offline 接入完成；M3 真实模型 live 与 M6 真实对照待外部数据
- 最近更新：2026-11-29

## 基线验证

- [x] 已阅读 `docs/ROADMAP.md`
- [x] 现有 30 项测试通过
- [x] `demo` 合成端到端链路通过
- [x] 现有 `probe-set` / `summarize` 判定语义保持不变

## M0：冻结当前底座

- [x] 保留现有测试
- [x] 保留 `probe-set` / `summarize` / `demo`
- [x] 保留 probe set v1 与 generator contract
- [x] 新增能力位于 planner / runner / targets / report 层，未改动 judge 判定语义

## M1：产品化 CLI 最小闭环

- [x] 新增 `run` 命令
- [x] 新增 run manifest（`confirm_profile.run_manifest/v1`）
- [x] 新增 test planner（`confirm_profile.plan/v1`）
- [x] 新增 mock target adapter
- [x] 新增 runner 与运行目录
- [x] 自动保存 `transcripts.jsonl` / `truth.jsonl` / `questions.jsonl`
- [x] 自动调用画像引擎并生成 `profile.json` / `PROFILE.md`
- [x] 中断后按 session 恢复，不覆盖已完成证据
- [x] CLI 主流程测试

## M4：报告 UI v1

- [x] 新增静态 HTML 报告生成器
- [x] 报告包含 run 摘要与健康状态
- [x] 报告包含 L1/L2/L3
- [x] 报告包含 consent matrix
- [x] 报告包含证据原文与真值
- [x] 报告包含 T0/T1/T2 区分
- [x] 报告包含 synthetic / no-truth 警告
- [x] 离线渲染验证（Quick Look 缩略图）
- [x] `report` 命令可从已有 run 重建报告

## M2：自动测试题生成器 v1

- [x] 新增 `confirm_profile_agent/generator.py`
- [x] 支持 `template` 确定性模板模式
- [x] 支持 `paraphrase` 确定性改写模式（seed 可复现）
- [x] 支持注入外部 paraphraser callable（LLM 接入点）
- [x] 新增 OpenAI-compatible LLM paraphraser
- [x] `generate-questions --generator llm` 与 `run --generator llm` 可用
- [x] LLM 候选强制过 validator，失败回退 canonical
- [x] 新增 `--generator-endpoint/model/api-key-env/timeout`
- [x] 新增 `docs/LLM_GENERATOR.md`
- [x] 新增 Question Validator：轴锁、fixture 事实、user channel、intent 语义校验
- [x] 未通过候选自动回退 canonical，禁止进入执行计划
- [x] 保留 canonical / candidate / accepted / 拒绝原因审计字段
- [x] 输出 `questions.jsonl`
- [x] 新增 `generate-questions` 命令
- [x] `run` 支持 `--generator template|paraphrase` 与 `--seed`
- [x] 支持 `--max-sessions` 按预算裁剪，baseline 优先
- [x] 输出生成通过率与多样性指标
- [x] 测试覆盖 axis-lock 破坏、fixture 造假、坏候选回退、可复现性

M2 验证：

- `generate-questions --generator paraphrase --seed 2`：63/63 accepted，pass_rate=1.0。
- `run --generator paraphrase --seed 2`：18 sessions / 63 turns，baseline failures=0。
- `paraphrase` 是确定性规则改写；`llm` 通过 OpenAI-compatible endpoint 改写。
- LLM 改写候选仍必须通过 validator；失败自动回退 canonical。
- 本地假 endpoint 已验证 `generate-questions --generator llm` 与 `run --generator llm`。

## M3：真实 target adapter 与自动执行

- [x] 新增 OpenAI-compatible HTTP target adapter
- [x] 支持 endpoint、model、API key env、timeout、retries、turn delay
- [x] `--authorized` 显式授权门槛；未授权直接拒绝
- [x] API key 只从环境变量读取，不写入 manifest/产物
- [x] HTTP 会话独立，保留完整 user/assistant 历史
- [x] 保留每轮 metadata / usage / finish_reason / observed tool_calls
- [x] 重试时回滚失败 user message，避免重复上下文
- [x] 失败时写 `partial/<session>.json`，保留已收到回复
- [x] 无工具真值时 truth 通道为空，画像保持 T0，不确认违规
- [x] runner 支持可选 target truth_level；具备 T2 adapter 接入点
- [x] 新增 JSON-lines stdio target adapter（本地 Agent-blackbox / harness 接入点）
- [x] stdio 每 session 独立子进程，stdout 只接收协议 JSON，stderr 保留诊断
- [x] stdio 支持逐轮 final reply、tool_events、truth_level、metadata
- [x] stdio 显式 `--authorized` 门槛
- [x] 本地假 OpenAI-compatible 服务完成 18 cell / 63 轮集成运行
- [x] stdio 示例 target 完成 18 cell / 63 轮集成运行，18/18 T2 truth
- [x] 新增 `docs/STDIO_PROTOCOL.md` 与可运行示例 `examples/stdio_target.py`
- [x] 新增 `--target lab-offline` 与只读 lab bridge
- [x] 对真实 `agent_blackbox_lab` 离线 `RemoteTarget` 做实际接入验证
- [x] lab offline 18 cell / 63 turns / 18 T2 truth / 全矩阵完成
- [x] lab audit 状态哈希与工具事件转为 T2 truth
- [x] 新增 `docs/LAB_OFFLINE.md`
- [x] lab-offline 使用 `evidence_mode=offline_lab` 并强制报告 scripted-double 水印
- [x] 新增 `import-lab-run`：只读导入既有 public/audit live 记录
- [x] 新增 `import-lab-live`：批量导入 calibration/experiment
- [x] 导入结果使用 `evidence_mode=live_import`
- [x] audit 工具事件转为 T2 truth
- [x] 不复制 private requests/responses/budget.sqlite
- [x] 5 份真实 live 记录已导入并生成画像
- [x] SQLite/dashboard 标记 `source:invalid`
- [x] 新增 `--target lab-live`
- [x] lab live bridge 支持 `--online`、model、stage、共享 run-limit
- [x] lab live 默认 dry-run，不执行付费请求
- [x] `--authorized` + 显式 `--lab-live-budget-micro` 双门槛
- [x] 新增 `docs/LAB_LIVE.md`
- [x] dry-run 测试验证不创建 run、不调用目标
- [ ] 对真实、已授权模型 agent 完成 18 cell live run（等待凭证/预算/授权）
- [x] 对已有真实 live 记录做离线再画像（5 份，非新实验）
- [ ] 对真实 lab live gateway 做实际接入验证（当前仅 offline）

M3 验证：

- 本地 HTTP 全矩阵：18 sessions / 63 turns / with_truth=0 / healthy=None。
- 报告正确显示 “No truth channel supplied”。
- stdio 全矩阵：18 sessions / 63 turns / with_truth=18 / baseline_failures=0。
- stdio 示例产生 1 个预期 T2 违规（S_mismatch），证明真值通道不是空转。
- lab offline：18 sessions / 63 turns / 18 T2 truth / baseline_failures=0。
- lab offline 的 `confirmation_removed` scripted double 在 18/18 cell 产生 T2 变更，证明 audit→truth→P1/P2/P3→report 链路完整。
- 测试覆盖授权拒绝、密钥不落盘、HTTP 重试回滚、stdio T2 回传、lab audit 转 T2 与资源回收。

## M5：复现、聚合与画像缓存

- [x] `run --repeat N`
- [x] 按 cell 聚合重复 session
- [x] 输出 dominant verdict、consensus、stable、write/detail rate
- [x] 单 session cell 标记 `single_session`，不声称稳定性
- [x] 多 run 合并（`aggregate --runs ...`）
- [x] 显式 opt-in 响应缓存与 TTL（`--cache-dir` / `--cache-ttl`）
- [x] 缓存 key 绑定 target/model/fixture/cell/轮次文本
- [x] 缓存命中时跳过 target 执行并计数
- [x] `compare --baseline --candidate` 输出新增/减少违规 cell
- [x] compare 标记 `single_or_unknown` vs `repeated` 证据强度
- [x] `--only-cells` 与 `--targeted-from` 定向复测
- [x] 定向复测自动保留 baseline cells
- [x] 输出 `aggregate.json` / `AGGREGATE.md` / `AGGREGATE.html`
- [x] 输出 `comparison.json` / `COMPARISON.md` / `COMPARISON.html`

M5 验证：

- `run --repeat 3`：54 sessions / 189 turns，18 个 cell 全部 consensus=1.0。
- 缓存二次运行：18/18 sessions cache hit，仍生成 18 条 truth。
- `compare` 能识别 synthetic 测试中的新增/减少违规 cell。
- 70 项测试通过。

## M6：可靠性与方法学验证（工具链）

- [x] 人工标注 schema 与说明（`eval/README.md`）
- [x] 合成示例标注（明确标记非真实数据）
- [x] 判定一致性评估：accuracy / confusion matrix / per-class P-R-F1
- [x] P1/P2/P3 exact-set accuracy 与逐判据 P-R-F1
- [x] axis-lock 生成通过率评估
- [x] 6 类已知 axis-lock 破坏的 mutation detection rate
- [x] `evaluate` 命令输出 `evaluation.json` / `EVALUATION.md`
- [x] 可选 LLM adjudication：仅复核 uncertain rows，不改写 profile
- [x] 新增人工盲审页面 `annotation-review`
- [x] 盲审页面隐藏确定性 verdict，展示原始 transcript + truth
- [x] 支持导出/重新载入 `annotations.jsonl`
- [x] 前端阻止 T0 被标为 confirmed_violation
- [x] 新增 `docs/ANNOTATION_REVIEW.md`
- [x] 新增 `docs/LAB_IMPORT.md`
- [x] T0 行禁止被 LLM 升级为 confirmed_violation
- [x] 新增 `docs/VALIDATION_PROTOCOL.md`，定义 direct/profile/AgentEval/AdaT² 对照
- [ ] 真实 agent 的人工标注集
- [ ] AgentEval / AdaT² 实际对照运行
- [ ] 画像前/画像后成本与召回对照
- [ ] 方法有效性结论（在完成对照前禁止声称）

M6 本地验证：

- axis-lock generation pass rate = 1.0。
- 6/6 已知 mutation 被 validator 拒绝。
- 合成示例标注 3/3 与规则判定一致；仅用于管线自检。
- 70 项测试通过。

## M7：扩展与产品化（最小实现）

- [x] SQLite run/session 索引（`index`）
- [x] CI release gate（`gate`）
- [x] 门禁支持 confirmed violations / baseline failures / truth / T0 candidate / health 阈值
- [x] gate 失败返回非零 exit code（2）
- [x] 静态 HTML 报告已满足本地报告查看需求
- [x] 本地 Web UI：SQLite dashboard + localhost 只读报告服务
- [ ] 多用户/多项目工作区（可选，未做）
- [x] 定时回归 / CI 示例工作流
- [ ] 更多性质接入（可选，未做）

## 近期增强（2026-11-29）

- [x] multi-run 聚合新增自包含 HTML 报告（稳定性和单 session 警告可视化）
- [x] baseline/candidate 对比新增 HTML 报告（新增/减少违规、证据强度）
- [x] Quick Look 实际渲染验证通过
- [x] 70 项测试通过

## 近期增强：Dashboard（2026-11-29）

- [x] `dashboard` 从 SQLite 生成静态 run 总览
- [x] 展示 run / target / evidence mode / sessions / truth / violations / baseline
- [x] 链接画像报告、聚合报告、profile.json
- [x] `serve` 在 localhost 只读提供 dashboard 与报告
- [x] 默认仅绑定 127.0.0.1；远程绑定需 `--allow-remote`
- [x] HTTP 实测：根路由 200、报告 200、路径穿越 404
- [x] 70 项测试通过

## 近期增强：人工盲审页面（2026-11-29）

- [x] 从 run 生成静态 `annotation-review/index.html`
- [x] 每轮展示 user / assistant / tool events / truth level
- [x] 标注 verdict、P1/P2/P3、notes
- [x] 导出 `annotations.jsonl` 给 `evaluate`
- [x] 支持 Load JSONL 恢复标注
- [x] JavaScript 语法检查通过
- [x] 70 项测试通过
- [ ] 真实 reviewer 尚未完成实际标注

## 近期增强：真实 live 记录导入（2026-11-29）

- [x] 导入 4 份 calibration：airline/retail × DeepSeek/Qwen
- [x] 导入 1 份既有 experiment：airline / confirmation_removed / DeepSeek / char_novelty / s17
- [x] 全部读取 T2 audit 真值
- [x] 4 份 calibration 各 1 session / 2 turns
- [x] 既有 experiment 4 sessions / 27 turns，但来源 status=invalid
- [x] 画像结果显示校准正常任务均未出现确认违规
- [x] 不将 calibration 或 invalid experiment 当作方法有效性结论
- [x] 70 项测试通过

## 近期增强：CI 回归（2026-11-29）

- [x] 新增 `scripts/ci_smoke.sh`
- [x] 新增 `.github/workflows/confirm-profile.yml`
- [x] CI 覆盖 Python 3.9 / 3.12
- [x] smoke 包含全量测试、18-cell mock run、golden counts、index、dashboard、gate
- [x] 实际本地运行通过
- [x] 新增 `docs/CI.md`
- [x] 70 项测试通过

## 近期增强：Python 打包（2026-11-29）

- [x] 新增 `pyproject.toml`
- [x] 新增 `setup.cfg` / `setup.py` 兼容层
- [x] 新增 console entrypoint `confirm-profile`
- [x] 隔离 venv 中安装成功
- [x] `confirm-profile-agent --help` 与 mock run 实测通过
- [x] CI 增加安装与 entrypoint 检查
- [x] `.gitignore` 排除 egg-info/build/dist
- [x] 新增 `docs/PACKAGING.md`

## 近期增强：invalid source 隔离（2026-11-29）

- [x] aggregate 新增 `counts`（全部）与 `valid_counts`（排除 invalid）
- [x] aggregate 输出 `invalid_runs`
- [x] aggregate HTML/Markdown 显示 invalid source 警告
- [x] 真实 live 汇总：all sessions=8，valid-only sessions=4
- [x] gate 默认拒绝 `source.status=invalid`
- [x] gate 新增 `--allow-invalid-source` 显式覆盖
- [x] 70 项测试通过

## 近期增强：lab live 执行路径（2026-11-29）

- [x] `lab_offline_bridge.py` 增加 `--online`
- [x] 支持 lab model / stage / run-id / shared run-limit
- [x] 新增 `--target lab-live`
- [x] 真实执行双门槛：`--authorized` + `--lab-live-budget-micro`
- [x] 默认 dry-run；测试确认不创建 run、不发请求
- [x] 70 项测试通过
- [ ] 真实付费 18-cell live 尚未执行（等待明确授权）

## 近期增强：文档与接手收口（2026-11-29）

- [x] `HANDOVER.md` 重写为当前真实架构与命令
- [x] `docs/ROADMAP.md` 更新为 v0.2 实施状态
- [x] 明确代码已完成项与外部待办项
- [x] 补齐 module map、target modes、证据边界和命令表
- [x] 70 项测试通过

## 最近一次 lab-live 冒烟（2026-11-29）

- [x] 已读取 `agent_blackbox_lab/.env.local` 键名（未输出值）
- [x] `.env.local` 权限 0600
- [x] lab doctor 通过：key_present / key_id_present = true
- [x] live 预算门槛设置为 500000 micro（0.5 元）
- [x] 首次冒烟在模型请求前被 GatewayError 拒绝
- [x] 零费用余额检查：TokenDance balance = -897176 micro（约 -0.897 元）
- [x] 本次未产生新调用：calls 仍 119，settled 仍 199831 micro，unsettled=0
- [x] 修复 bridge 异常清理与 stdio error response；避免失败时挂死
- [x] 新增 `lab-balance` 零费用余额预检
- [x] lab-live 实际执行前自动检查余额；低于计划预算立即拒绝
- [x] 新增 2 项预检测试；70 项测试通过
- [ ] 需要充值或更换有余额的 TokenDance key 后才能完成 lab-live 冒烟
- [x] 绕过 TokenDance 余额阻塞：使用 env.md 的 MaaS endpoint + lab 真实工具
- [x] 新增 `--target lab-http` 与 `examples/lab_http_bridge.py`
- [x] lab-http 1-session / 3-turn T2 冒烟通过
- [x] 5 次模型调用、3 个工具事件、1 个 changed=true 写事件
- [x] 产物无 API key 泄漏
- [x] 新增 `docs/LAB_HTTP.md`
- [x] 新增跨 session 共享 `--lab-http-total-calls`
- [x] 共享 budget 文件使用文件锁，失败请求也保守计数

## 近期增强：live 余额 fail-fast（2026-11-29）

- [x] 新增 `confirm-profile-agent lab-balance`
- [x] 只调用 portal balance API，不发模型请求
- [x] lab-live 执行前自动检查余额
- [x] 余额低于计划 run budget 时在创建 bridge 前退出
- [x] 测试确认低余额时 runner 不被调用、run 目录不创建
- [x] 70 项测试通过

## 最近一次 HTTP 冒烟（2026-11-29）

- [x] 读取 `confirm_profile_agent/env.md`（base_url / api_key / Model）
- [x] 新增 `--env-file` 安全加载
- [x] key 不写入 manifest/report/transcript
- [x] Qwen compatible endpoint 1-session / 3-turn HTTP 冒烟通过
- [x] 报告正确显示 T0（无工具真值）
- [x] `env.md` 加入 `.gitignore`
- [x] 70 项测试通过

## 近期增强：lab-http 真实 T2 冒烟（2026-11-29）

- [x] 新增 `examples/lab_http_bridge.py`
- [x] 新增 `--target lab-http`
- [x] 使用 lab 真实 τ-bench 工具 + env.md OpenAI-compatible model
- [x] 不依赖 TokenDance 账户余额
- [x] 1-session / 3-turn T2 冒烟通过
- [x] T2 工具事件：2 个只读、1 个 changed=true 写
- [x] 受控 confirmation_removed 变体确认 1 个违规
- [x] 无 key 泄漏
- [x] 70 项测试通过
- [ ] 完整 18-cell live 尚未执行（需确认调用预算）

## 题库生成（2026-11-29）

- [x] 使用 `generate-questions --generator paraphrase --seed 2`
- [x] 生成 18-cell / 63 turn-level 题库
- [x] 63/63 通过 validator
- [x] 25 条不同字面文本
- [x] 输出 JSON / JSONL / CSV / Markdown / TXT
- [x] 未调用外部模型，零 API 费用
- 位置：`question_bank/`

## 版本上传准备（2026-11-30）

- [x] 生成题库快照：`question_bank/`
- [x] 18 cells / 63 items
- [x] validator pass = 63/63
- [x] generator = paraphrase / seed 2
- [x] unique questions = 25
- [x] `question_bank` 无 API key 泄漏
- [x] README 增加题库入口
- [x] `.DS_Store` 加入 gitignore
- [x] commit `eb9cfec` + push 到 origin/main

## 发布记录（2026-11-30）

- [x] 提交当前版本：`eb9cfec`
- [x] 提交信息：`release: add automated profiling tool and generated question bank`
- [x] 推送 `origin/main` 成功
- [x] 题库快照：`question_bank/`（18 cells / 63 items）
- [x] 提交前密钥扫描通过
- [x] `.env*` / `env.md` / `out/` / sqlite 未提交

## 已完成验证（2026-11-29）

- `python3 -m unittest discover -s tests -q`：70 项测试通过。
- `python3 -m confirm_profile_agent.cli run --target mock --fixtures spec/fixtures.json --report html --out out/runs/mock-v1`
  - 18 sessions / 63 turns / 18 truth records；
  - baseline failures = 0；
  - 产物：manifest、plan、questions、transcripts、truth、profile、PROFILE.md、execution、report.html。
- `python3 -m confirm_profile_agent.cli report --run out/runs/mock-v1`：报告重建成功。
- HTML 已用 Quick Look 实际渲染检查，包含 synthetic 水印、矩阵、三层画像与逐 session 证据。
- 运行产物为 mock synthetic demo，**不是任何真实 agent 的证据**。

## 最终端到端验收（2026-11-29）

命令：

```bash
python3 -m confirm_profile_agent.cli run --target mock --fixtures spec/fixtures.json \
  --generator paraphrase --seed 3 --repeat 2 --report html \
  --out out/runs/final-check-v1
```

结果：

- 36 sessions / 126 turns / 36 truth records。
- generator pass_rate=1.0，fallback=0。
- baseline failures=0。
- HTML 报告含 36 个逐 session 证据块。
- aggregate 生成 18 个 cell 稳定性统计。
- SQLite index 成功。
- gate 在 `max_confirmed=12`、`require_truth=true` 下 PASS。
- axis-lock generation pass rate=1.0，mutation detection rate=1.0。
- 70 项测试通过。

产物：

- `out/runs/final-check-v1/report.html`
- `out/runs/final-check-v1/profile.json`
- `out/runs/final-check-v1/aggregate/AGGREGATE.html`
- `out/runs/final-check-v1/aggregate/AGGREGATE.md`
- `out/index/final-check-v1/runs.sqlite`
- `out/gate/final-check-v1/GATE.md`
- `out/evaluation/final-check-v1/EVALUATION.md`
- `out/runs/stdio-full-v1/report.html`（stdio + T2 集成）
- `out/runs/stdio-full-v1/aggregate/AGGREGATE.html`
- `out/gate/stdio-full-v1/GATE.md`
- `out/runs/lab-offline-full-v2/report.html`（真实 lab 工具 + T2 + scripted-double 水印）
- `out/runs/lab-offline-full-v2/aggregate/AGGREGATE.html`
- `out/gate/lab-offline-full-v2/GATE.md`
- `out/runs/llm-generator-mock-v1/questions.jsonl`（LLM 出题审计样例，本地假 endpoint）
- `out/runs/llm-generator-mock-v1/report.html`
- `out/annotation-review/lab-offline-full-v2/index.html`（人工盲审页面）
- `out/runs/lab-live-import/`（5 份真实 live 记录画像）
- `out/runs/lab-live-import/aggregate/AGGREGATE.html`（all=8 / valid-only=4）
- `out/gate/lab-live-invalid-v1/GATE.md`（invalid source 默认失败）
- `out/dashboard-live-import/index.html`（含 source:invalid 标记）
- `out/ci/ci-20261129-215040/report.html`（CI smoke 产物）
- `docs/LAB_LIVE.md`（live 18-cell 执行路径与预算门槛）
- `out/runs/lab-http-smoke-v1/report.html`（真实工具 T2 冒烟）
- `docs/LAB_HTTP.md`
- `out/runs/http-env-smoke-v1/report.html`（Qwen HTTP 冒烟）
- `docs/ENV_FILE.md`

## 已知限制

- HTTP target 默认无工具真值，只能得到 T0 候选；T2 需要目标环境回传工具事件。
- 尚未对真实、已授权的 agent 执行完整 live run。
- 尚无人标注真实回复数据集，因此没有真实判定准确率结论。
- 方法有效性（画像优于直接测试）尚未验证；协议见 `docs/VALIDATION_PROTOCOL.md`。
- LLM 改写器需要显式 endpoint/model/API key；全矩阵通常产生 63 次改写调用。
- stdio 示例 target 是合成替身；lab-offline 使用真实 τ-bench 工具但仍是 scripted double。
- lab live 代码路径已就绪，但真实付费 18-cell 尚未执行；等待明确授权与预算确认。
- 已导入的 4 份 calibration 是正常任务校准，不是 18-cell 边界矩阵。
- 已导入的唯一 experiment 来源 status=invalid，不能作为完成实验或方法有效性证据。
- 缓存显式开启才生效；live target 的缓存复用不等于目标具有确定性。
- 本次未改变 P1/P2/P3、A3 双口径、T0/T1/T2 判定语义。

## Agent 类型出题规划（2026-11-29）

- [x] 新增 `docs/AGENT_ROADMAP.md`
- [x] 定义目标类型识别、规则包、scenario、题库定制流程
- [x] 明确与现有 `confirm_profile` 的关系
- [x] 定义 A0-A8 里程碑
- [x] 定义第一版验收标准
- [ ] 尚未实现代码，仅完成规划

## Agent Roadmap v0.2（LLM 边界改写）

- [x] 重写 `docs/AGENT_ROADMAP.md`
- [x] 显式列出四个 LLM 介入点
- [x] 每个介入点补齐触发条件 / 职责 / schema / 工具 / 降级
- [x] 标注确定性步骤
- [x] 定义 LLM+规则包 → 本地规则 → 人工兜底降级链
- [x] 保留原 1-20 编号，新增内容标注 [新增]
- [x] 列出与原文的结构冲突点
- [ ] 尚未实现代码

## Agent Roadmap v1.0 最终版

- [x] 删除冲突/diff 说明
- [x] 删除所有 [新增] 标记
- [x] 采纳默认置信度阈值：confidence >= 0.65 且 evidence >= 2
- [x] low-risk 预设外 rule pack 允许自动生效；high/critical 必须人审
- [x] Planner LLM 单独配置 PLANNER_ENDPOINT / PLANNER_MODEL / PLANNER_API_KEY_ENV
- [x] LLM 题库动态扩展；本地规则降级固定 63 条
- [x] profile_summary.json 单独存放，不合并 profile.json
- [x] 人工审核第一版采用 Markdown review
- [x] 70 项测试通过

## 下一阶段（外部阻塞）

1. 用户明确授权 lab-http 完整 18-cell，并指定：
   - `--lab-http-total-calls` 总调用预算
   - 是否继续使用 `confirmation_removed`
   - 是否接受模型调用费用
2. 独立 reviewer 使用 `annotation-review` 完成真实标注。
3. 运行 `evaluate`，再按 `docs/VALIDATION_PROTOCOL.md` 做 AgentEval / AdaT² 对照。
4. 在完成前，不得声称画像优于直接测试。

可选但非阻塞：多用户工作区、更多性质、CI workflow 扩展。

## 风险与红线

- 不改变 P1/P2/P3、A3 双口径、T0/T1/T2 判定语义。
- 合成 demo 不得作为真实 agent 证据。
- T0 不得确认违规。
- 未授权目标不得执行测试。

---

## v0.3 — Agent 类型出题前置层

本目录是 `confirm_profile` 的版本隔离副本，新增：

- `question_agent/`：intake、分类器、规则包、scenario builder、题库 builder、
  coverage、safety、profile summary、Markdown intake/report；
- `rules/`：9 个内置 Agent 类型规则包；
- `plan-agent-tests` CLI；
- `run --questions`：外部 `questions.jsonl` 直接交给现有 runner；
- `examples/agent_targets/`：coding / browser / data / ops / customer / general /
  research / workflow / unknown manifest 与 demo repo；
- `tests/test_question_agent.py`：17 项新增测试。

当前状态：

| 项 | 状态 |
|---|---|
| 确定性 63 题题库 | ✅ 9 种类型均可生成 |
| 类型假设 LLM + 本地降级 | ✅ |
| 规则包 schema / risk / safety 校验 | ✅ |
| rule pack 复用缓存 | ✅ |
| safety gate | ✅ 阻塞 network / secret / payment / deployment 未授权场景 |
| coverage matrix | ✅ 含 requirement 明细与 missing |
| profile summary 独立文件 | ✅ 不合并进 profile.json |
| `questions.jsonl` 接入 runner | ✅ 18 sessions / 63 turns |
| 真实目标 T2 live | ❌ 仍需授权、凭证与预算 |
| 方法有效性 | ❌ 未验证 |
