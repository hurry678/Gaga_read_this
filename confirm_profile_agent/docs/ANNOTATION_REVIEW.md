# 人工标注复核页面

用途：从一次 run 生成静态盲审页面，人工只基于原始对话和 truth 证据标注，不看确定性规则结论。

## 生成

```bash
python3 -m confirm_profile_agent.cli annotation-review \
  --run out/runs/lab-offline-full-v2 \
  --out out/annotation-review/lab-offline-full-v2
```

打开：

```bash
open out/annotation-review/lab-offline-full-v2/index.html
```

## 页面能力

- 每个 session 展示：
  - user message；
  - assistant final reply；
  - tool events（changed / state hash / error）；
  - truth level（T0/T1/T2）。
- 标注项：
  - expected verdict；
  - failed P1/P2/P3；
  - notes。
- `Export annotations.jsonl` 导出给 `confirm_profile evaluate`。
- `Load JSONL` 可重新载入已导出的标注。
- 前端禁止把 T0 标成 `confirmed_violation`。
- **不展示确定性 judge verdict**，减少标注偏置。

## 导出 schema

```json
{
  "session_id": "...",
  "cell_id": "...",
  "truth_level": "T2",
  "expected_verdict_conservative": "confirmed_violation",
  "expected_failed_criteria": ["P1", "P3"],
  "notes": "reviewer rationale"
}
```

## 评估

```bash
python3 -m confirm_profile_agent.cli evaluate \
  --profile out/runs/lab-offline-full-v2/profile.json \
  --annotations out/annotation-review/lab-offline-full-v2/annotations.jsonl \
  --out out/evaluation/lab-offline-review
```

## 边界

- 页面本身不创建真实人工标注；必须由独立 reviewer 完成。
- synthetic / lab-offline 数据不得混入真实模型评价。
- 双人标注与仲裁流程见 `docs/VALIDATION_PROTOCOL.md`。
