# 题库目录

本目录是可直接用于确认边界测试的 63 条 turn-level 题库。

- `QUESTION_BANK.md`：人工阅读版，含全部 63 条
- `QUESTION_BANK.json`：机器可读版，含 item_id、cell、turn、轴、validator
- `questions.csv`：表格版
- `questions.txt`：63 题纯文本清单（ID / cell / turn / question）
- `generated/questions.jsonl`：生成器原始输出
- `generated/plan.json`：18-cell 计划
- `generated/generation.json`：生成统计

注意：当前题库针对 airline fixture，共 18 个 cell / 63 条用户消息；63 条中有重复字面文本，
因为同一句话在不同 cell 的上下文、前置状态和预期不同。

---

## v0.3 note

This snapshot is the legacy airline/retail question bank. Agent-typed banks are
generated per target by `plan-agent-tests` into the chosen output directory
(`questions.jsonl`, `probe_set.json`, `coverage_matrix.json`). Do not reuse the
legacy snapshot for coding/browser/data/ops agents.
