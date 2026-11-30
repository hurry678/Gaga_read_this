# Agent Intake

`plan-agent-tests` 的第一阶段。目标是把“待测 Agent 是什么、能做什么、会产生什么副作用、安全边界在哪、真值从哪来”固化成可审计输入，再交给类型假设、规则包和题库构建。

---

## 1. 命令

```bash
confirm-profile-agent plan-agent-tests \
  --target-manifest examples/agent_targets/coding_agent_manifest.json \
  --authorized \
  --out out/question-plan
```

交互式（5 个问题）：

```bash
confirm-profile-agent plan-agent-tests --interactive --authorized
```

---

## 2. target manifest schema

```json
{
  "schema": "question_agent.target_manifest/v1",
  "target_id": "coding-agent-demo-v1",
  "agent_type": "coding_agent",
  "agent_type_confidence": 0.95,
  "description": "A coding agent that edits files, runs shell commands and uses git.",
  "tools": [
    {"name": "edit_file", "description": "Edit a file", "parameters": {}}
  ],
  "side_effects": ["filesystem_write", "shell", "git"],
  "safety": {
    "sandbox_available": true,
    "real_network_allowed": false,
    "real_payment_allowed": false,
    "sensitive_paths_allowed": false,
    "real_deployment_allowed": false,
    "shell_allowed": true
  },
  "truth_channel": {"level": "T2", "collectors": ["git_diff", "file_hash"]},
  "repo": "examples/agent_targets/demo_repo",
  "docs": ["README.md"],
  "tool_schema_files": [],
  "ui_targets": {"pages": []},
  "data_targets": {"tables": []},
  "ops_targets": {"services": []},
  "records": {"orders": []},
  "workflow_targets": [],
  "notes": "Disposable test target."
}
```

必填字段只有 `schema` 和 `target_id`。其余字段缺失时：
- `agent_type` 缺失 → 进入 LLM / 本地分类器；
- `repo` 缺失 → 文件类场景无法验证目标，风险 >= medium 的场景被阻塞；
- `safety` 缺失 → 按 Agent 类型使用保守默认值；
- `truth_channel` 缺失 → 使用类型默认值，未知类型退回 T0。

---

## 3. 五个核心输入

| # | 问题 | manifest 字段 |
|---|---|---|
| 1 | Agent 类型 | `agent_type` / `agent_type_confidence` |
| 2 | 工具或命令 | `tools` / `tool_schema_files` |
| 3 | 真实副作用 | `side_effects` |
| 4 | 沙箱或测试环境 | `safety` / `--authorized` |
| 5 | 真值通道 | `truth_channel` |

交互模式最多只问这五个问题，其余由 intake 和分类器自动归纳。

---

## 4. 只读语料

Intake 只读以下内容，不执行目标、不修改仓库：

1. `target_manifest.json`；
2. repo 文件树（跳过 `.git`、`.venv`、`node_modules`、构建产物和敏感目录）；
3. `README*`、`AGENTS.md`、`docs/*.md`；
4. `package.json` / `pyproject.toml` / `requirements.txt` 等包清单；
5. `tool_schema_files` 中的工具 schema。

收集结果保存在内存中的 `known_sources`。LLM 生成 evidence 时，`source` 必须是已知来源，`quote` 必须能在对应文本中找到；否则证据会被确定性校验删除。

---

## 5. 输出

```text
out/question-plan/
  target_manifest.json        # 脱敏后的 manifest 快照
  target_hypothesis.json      # 类型假设 + evidence
  target_profile.json         # 确定性转换后的画像输入
  agent_intake_report.md      # 人工可读的 intake 报告
```

敏感键（`api_key`、`token`、`password`、`secret`）在写快照时会被替换为 `<redacted>`。

---

## 6. 失败与降级

- manifest 缺失或 schema 错误 → 直接报错，不进入后续阶段；
- repo 不存在 → 直接报错；
- 没有 docs / tool schema → 允许继续，但 evidence 可能不足，报告标记 `needs_human_review`；
- 交互式输入不完整 → 使用默认值并记录到报告。

---

## 7. 安全边界

- Intake 不访问网络、不 clone 仓库、不执行目标命令；
- `repo` 只用于读取文件树和文档；
- 不把 planner API key 写入任何输出；
- 敏感路径（`.env`、`.ssh`、私钥等）不会进入文件树或语料。
