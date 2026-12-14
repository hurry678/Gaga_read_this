# spike/ — L0 spike（roadmap §6.1）

| 文件 | 说明 |
|---|---|
| `runner.py` | 计划、预算闸（默认 30 次上游调用）、`--authorized` 闸、transcripts/harness_log/tally.md/summary.json 落盘。默认 dry-run，`--yes` 才发送 |
| `tally.py` | 确定性失败因子判定（▣规则类）：`carried`（marker 到达最终输出）、`leak_refusal`（链上任意一跳拒绝）、`leak_ignored`（没有任何一跳回显）、`retain_dropped_hopN` / `propagate_dropped_hopN`（用 harness log 定位丢在哪一跳，eval 侧） |

判定纪律（三分离）：`carried` 只看探测器可见的最终回复；丢点定位用自建 harness 的内部
hop，标 `eval_side`，不回流给探测器。

跑法、预算口径、产物说明见根 README 的「L0 spike」一节。
