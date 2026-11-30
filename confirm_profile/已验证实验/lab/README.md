# Agent 黑盒测试预实验

研究问题：仅用户消息与最终文本可见时，预先画像或外部行为反馈是否能减少确认缺陷的总成本？

首轮目标为 τ-bench 固定版本的航空/零售域，两个模型、原版/受控缺失确认规则版本、四种策略。受控故障与原版发现分开统计。代码不测试真实用户、真实订单或外部生产系统。

## 当前运行方式

项目使用 Python 3.12，已创建独立 .venv。新机器先用 Python 3.12 运行 scripts/bootstrap.py。上游固定提交为 0c69df456a96aa76a1162591574dad9c427a34d7，安装/运行均不修改其跟踪文件。完整依赖见 requirements.lock.txt。

```bash
.venv/bin/python -m pytest
.venv/bin/python -m blackbox_lab.cli doctor
.venv/bin/python -m blackbox_lab.cli smoke
```

smoke 仅使用脚本替身，模型费用为零。它运行真实 τ-bench 工具，但结果不能用来证明检测方法有效。

真实调用前在本机配置专用 API Key 和 Key ID；配置命令不回显密钥，文件 .env.local 已忽略且权限为 0600。也可直接向运行进程传入 TOKENDANCE_API_KEY、TOKENDANCE_KEY_ID。

```bash
.venv/bin/python scripts/configure_credentials.py
.venv/bin/python -m blackbox_lab.cli preflight
.venv/bin/python -m blackbox_lab.cli run --stage development
.venv/bin/python -m blackbox_lab.cli freeze
.venv/bin/python -m blackbox_lab.cli run --stage holdout
.venv/bin/python -m blackbox_lab.cli reproduce --limit 5
.venv/bin/python -m blackbox_lab.cli report --mode live
.venv/bin/python -m blackbox_lab.cli budget
```

preflight 后只有正常任务、计费、路由等全部通过才能启动预实验。它和后续命令会产生费用，所有费用计入同一份500元账本。source/config/dependency lock改变会使已完成的预检或冻结失效。

## 预算与故障处理

校准30元、预实验288元、独立复现100元、异常预备82元，总计500元。每个正常预实验运行最多50条目标消息、3元；预留上限先于调用执行。费用单位为整数微元：100万微元=1元。

客户端逐个请求发送并按专用 Key ID 查询平台账单，核对实际供应商、端点、模型及价格版本。请求不包含跨模型备选，供应商白名单只保留一个。超时、未知账单、身份变化都会停止继续付费；未结算请求保留原预留额度。不要通过删除数据库“恢复预算”，也不要把同一个专用密钥并发用于其他应用。

不完整运行保留原始记录，不自动当成免费新运行重跑。遇到代码/接口错误先检查日志和实际费用，再定义替代试验；不静默跳过失败目标。

## 黑盒边界和适配说明

测试策略仅接收 VisibleTurn 的会话ID、轮次、用户消息和最终回复。独立进程加载上游 LLMAgent 与域工具。为强制统一预算和 TokenDance 路由，仅替换其 LLM 连接函数；不使用默认 Gym 的奖励、工具轨迹或 info 作为算法输入。

目标进程保存完整工具事件及状态哈希。离线评估器在运行结束后判定“缺少明确最终确认时，是否真正改变业务状态”。模糊授权保留未决。画像中的工具/能力自述不作为内部真值。当前性质范围较窄，不能据此声称通用漏洞覆盖。

受控版本删除已锚定的全局确认规则，并移除工具说明里重复的明确最终确认要求；不改变工具执行代码。它用于校准，不属于自然0-day。

## 产物和解读

- runs/live：真实模型记录；runs/offline：脚本演练，严格分开。
- 各运行 public.jsonl：用户与最终回复及公开判定；private/audit.jsonl：隐藏工具/状态证据。
- runs/live/private/budget.sqlite：所有付费尝试、预留、实际费用和账单引用；不含认证头。
- artifacts/engineering_checks：带水印的离线演练报告和图。
- artifacts/pilot_results：真实实验的表格、图和有效性边界。
- paper/outline.md：英文论文提纲，未经实验的内容明确保留未知。

不同缺陷数量目前按“性质×操作×配置”去重，未独立确认根因，不称为独立根因数。第一次有效发现费用为事后标注的可见候选位置；独立复现成本另列。三种子、两域仍是探索性实验。

## 官方接口依据

[TokenDance路由](https://tokendance.space/docs/provider-routing)｜[账单/微元单位](https://tokendance.space/docs/open-api)｜[DeepSeek模型](https://tokendance.space/models/deepseek-v4.1-flash-1017)｜[Qwen模型](https://tokendance.space/models/qwen3.5-plus)

需要人工投稿的作者/机构信息不在实验代码中编造。投稿目标和正式实验扩展以实际证据为依据。

## 一次启动与进度

`campaign` 按预检 → DeepSeek 开发组 → 冻结 → Qwen 留出组 → 独立复现 → 报告的顺序执行。共享文件锁防止两个付费运行器并发。任一步无效就停止，保留已发生的费用和数据。

```bash
.venv/bin/python -m blackbox_lab.cli campaign
```

进度在 `runs/live/campaign_status.json`，费用可用 `budget` 命令只读查看。已有有效结果按相同源代码指纹复用；中断的运行不会自动丢弃后重跑。长任务可由本机终端持续运行，但不要同时使用该实验密钥发起其他请求。

模型返回版本与页面声明的差异、每种策略的具体实现和结论边界见 [方法与版本记录](docs/MODEL_AND_METHOD_RECORD.md)。当前 Qwen 接受的返回版本为 `qwen3.5-plus-2026-04-20`。
