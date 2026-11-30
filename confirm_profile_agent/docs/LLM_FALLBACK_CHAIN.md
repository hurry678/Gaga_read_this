# LLM Fallback Chain

Planner LLM 是可选加速器，不是安全边界。任何阶段失败都必须能够退回确定性路径，并在报告中标记。

---

## 1. 配置

Planner LLM 与被测 Agent、旧 question generator 分开配置：

| 变量 | 作用 |
|---|---|
| `PLANNER_ENDPOINT` | OpenAI-compatible base URL，例如 `https://host/v1` |
| `PLANNER_MODEL` | planner 模型名 |
| `PLANNER_API_KEY_ENV` | 存放 key 的环境变量名（默认 `PLANNER_API_KEY`） |

CLI 覆盖：

```bash
confirm-profile-agent plan-agent-tests \
  --target-manifest target.json \
  --planner-endpoint http://127.0.0.1:8000/v1 \
  --planner-model qwen-planner \
  --planner-api-key-env PLANNER_API_KEY \
  --out out/question-plan
```

约束：

- key 只从环境变量读取；
- key 不写入 manifest、audit、报告或缓存；
- 本地 endpoint（127.0.0.1 / localhost）允许无 key；
- `--no-llm` 强制关闭；
- `--force-llm` 即使 manifest 已有类型也调用 LLM 复核。

---

## 2. 各阶段降级链

### 2.1 类型假设

```text
manifest 已提供类型且 confidence >= 0.65 且与工具匹配
    ↓
LLM 类型假设
    ↓
确定性 schema + evidence 引文校验
    ↓
confidence >= 0.65 且 evidence >= 2
    ↓
本地类型缓存
    ↓
确定性关键词分类器（needs_human_review=true）
    ↓
unknown_agent
```

LLM 输出被拒的常见原因：
- schema 不完整；
- agent_type 不在白名单；
- confidence 越界；
- evidence source 不存在；
- evidence quote 在语料中找不到；
- 可验证 evidence 少于 2 条。

被拒的 evidence 会写入 `target_hypothesis.json.llm_metadata.rejected_evidence`。

### 2.2 规则包

```text
内置 rule pack 覆盖率 >= 0.6
    ↓
rule pack cache
    ↓
LLM 草拟 rule pack
    ↓
schema / risk / safety 校验
    ↓
low/medium 自动生效；high/critical 转人工审核并回退内置
    ↓
unknown_agent 内置规则包
```

### 2.3 题库

```text
确定性 63 题 canonical bank
    ↓
LLM 按 session 改写
    ↓
每题重新通过 validator
    ↓
拒绝的候选回退 canonical
    ↓
LLM 不可用时全部 local_rule_fallback
```

题目来源字段：
- `llm`：LLM 改写通过 validator；
- `fallback_after_reject`：LLM 改写被拒，使用 canonical；
- `local_rule_fallback`：未调用 LLM 或该 session LLM 失败。

`generation.json.mode` 可能是 `llm`、`llm_with_rewrite_fallbacks`、`mixed`
或 `local_rule_fallback`。

### 2.4 画像摘要

```text
LLM profile_summary
    ↓
字段校验 + 禁止 verdict 字段
    ↓
失败则 deterministic_template
```

`profile_summary.json` 始终是独立文件，不合并进 `profile.json`。

---

## 3. 可用性检测

`PlannerConfig.available()` 的条件：

1. 未设置 `--no-llm`；
2. `endpoint` 与 `model` 均存在；
3. 有 API key，或 endpoint 是本地地址。

报告中记录：
- `llm_available`；
- `calls` / `failures`；
- `calls_by_purpose` / `failures_by_purpose`。

---

## 4. 审计

每次调用写入 `audit/llm_calls.jsonl`：

```json
{
  "purpose": "rewrite_bank",
  "model": "planner-model",
  "endpoint_host": "127.0.0.1:8000",
  "prompt_sha256": "...",
  "response_sha256": "...",
  "ok": true,
  "error": "",
  "elapsed_ms": 120
}
```

只记录哈希，不记录 prompt/response 正文，也不记录 key。

---

## 5. 失败统计

`plan_manifest.json`、`agent_intake_report.md` 和 `generation.json` 中保留：

- LLM 调用次数；
- 失败次数；
- 改写回退次数；
- 每题来源统计；
- fallback 路径。

这保证“LLM 不可用”不会被静默掩盖。

---

## 6. 安全不变量

- LLM 不执行目标；
- LLM 不修改目标仓库；
- LLM 不决定安全边界；
- LLM 不生成最终 `questions.jsonl`（只能生成候选，经 validator 后由确定性代码落盘）；
- LLM 不修改 P1/P2/P3 或 T0/T1/T2 判定；
- LLM 摘要不进入 deterministic profile。
