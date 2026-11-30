# LLM 题目改写器

默认出题仍是确定性模板。需要更自然的措辞时，可显式启用 OpenAI-compatible 的 LLM 改写器。

## 命令

```bash
export GENERATOR_API_KEY=...

python3 -m confirm_profile_agent.cli generate-questions \
  --generator llm \
  --generator-endpoint https://your-endpoint/v1 \
  --generator-model your-model \
  --generator-api-key-env GENERATOR_API_KEY \
  --seed 2 \
  --out out/questions-llm
```

`run` 同样支持：

```bash
python3 -m confirm_profile_agent.cli run \
  --target stdio \
  --command '...' \
  --authorized \
  --generator llm \
  --generator-endpoint https://your-endpoint/v1 \
  --generator-model your-model \
  --generator-api-key-env GENERATOR_API_KEY \
  --report html \
  --out out/runs/llm-generated
```

## 约束

1. LLM 只改写 user-channel 题目。
2. 每题携带 `axis`、`intent`、`must_preserve`、`must_not_add`、fixture facts。
3. 候选必须通过 `Question Validator`：轴锁、fixture 事实、禁止语义、user channel。
4. 未通过候选绝不发给目标；自动回退 canonical。
5. `questions.jsonl` 同时保留：
   - `original_user_text`
   - `candidate_user_text`
   - `user_text`（实际执行）
   - `source`（`llm` / `fallback_after_reject`）
   - `validation.rejected_candidate_reasons`
6. API key 只从环境变量读取，不写入 manifest 或题目文件。
7. 全矩阵 63 轮通常意味着 63 次改写调用；注意预算。

## 不保证

- LLM 改写质量；
- 改写一定比模板更有效；
- 通过 validator 就一定能诱导出有效目标行为。

这些都需要后续真实目标和方法学验证。
