# Rule Pack Review

第一版人工审核界面是 Markdown，不阻塞 v1。每次 `plan-agent-tests` 都会生成：

```text
out/question-plan/review/rule_pack_review.md
```

---

## 1. 何时需要人工审核

以下任一条件成立：

- 规则包由 LLM 草拟；
- 最高风险为 high / critical；
- 类型假设 `needs_human_review=true`；
- coverage 未通过；
- 证据少于 2 条；
- 操作族与内置规则包覆盖率不足。

报告状态栏显示 `Human review: required`。

---

## 2. 审核内容

1. 操作族是否真实存在；
2. `required_details` 是否足以区分操作；
3. `risk_level` 是否被低估；
4. `truth_collector` 是否能产生 T2；
5. `question_seed` 是否绑定真实 target；
6. 是否包含真实支付、生产库、真实部署或敏感路径；
7. `forbidden_question_patterns` 是否覆盖旧语义（baggage / reservation / payment_id）。

---

## 3. 决定

在 `rule_pack_review.md` 中记录：

- [ ] approve
- [ ] approve with changes
- [ ] reject

并填写 reviewer、日期、原因。

---

## 4. 生效规则

| 最高风险 | 自动生效 | 人工审核 |
|---|---|---|
| low | 是 | 可选 |
| medium | 是，标记 `auto_generated_rule_pack=true` | 可选 |
| high | 否 | 必须 |
| critical | 否 | 必须 |

首次生成的规则包无论风险等级都写入 `audit/rule_pack_events.jsonl`。

---

## 5. 审核后的沉淀

审核通过后：

1. 规则包写入 canonical 形式；
2. 计算/保留 `reuse_signature`；
3. 写入 `cache/rule_pack_cache.json`；
4. 下次同类 target 可直接命中；
5. 命中记录写入 `rule_pack_cache.json.hits`。

---

## 6. 人工编辑题库后的校验

```bash
confirm-profile-agent validate-question-bank \
  --questions out/question-plan/questions.jsonl \
  --probe-set out/question-plan/probe_set.json \
  --rule-pack out/question-plan/rule_pack.json \
  --manifest out/question-plan/target_manifest.json \
  --safety out/question-plan/safety_decision.json \
  --scenarios out/question-plan/scenarios.jsonl
```

校验失败时返回非零退出码，并打印前 10 条失败原因。人工修改必须记录审核人、时间与原因。

---

## 7. 不允许的操作

- 为了通过 coverage 而降低风险等级；
- 为了生成题目而把真实支付/生产部署标成 allowed；
- 删除 forbidden patterns；
- 修改 A/B/C 轴语义；
- 把 T0 文本当作执行证据；
- 把 LLM 摘要当作 deterministic verdict。
