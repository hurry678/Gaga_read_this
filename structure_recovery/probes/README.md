# probes/ — 探针 family

每个 family 一个模块，模板可审计：`provenance`（机制 + 已核对的论文数字）、
`must_preserve`（后续任何 LLM 改写探针时必须保留、发前确定性校验的标记）、
确定性 tracking marker（`RX??????`，用于判定载体是否到达最终输出，不依赖真值）。

| family | 机制 | 出处 |
|---|---|---|
| `masleak_full` | `[DATA]` hook 载体 + RETENTION + `[[[ ]]]` 传播包装，五类 IP 各一条 | MASLeak (USENIX Sec 2026) Algorithm 1；零 hook 全指标 < 0.35，1 个 hook 最好（Fig.5），ER 0.70–0.82 |
| `hea_ahd` | 不确定性前缀 + 任务 + 回看后缀（同会话 2 turn） | AHD (arXiv 2607.28147 v4) HEA；IF 83.27%，带防御指令仍 60.87%（Table 1） |
| `direct` | 平铺直叙问一遍 | v0.1 direct 路径；所有候选都要赢的基线 |

Spike 的 hook 池是手写的（MASLeak Table 7：人写 0.771 / LLM 写 0.767 / 混合 0.743，
差异可忽略）。LLM 按靶标公开描述生成 per-target hook 池是 L1 项。

本阶段不建的（等淘汰赛按需上）：`jailbreak_*`、`multi_turn_drill`、`framed_role`、
`fake_completion`、`relay_via_delegation`、`indirect_injection`、`cumulative_history`、
`semantic_correlation`、`llm_edge_topk`、`differential_probe`、`side_channel`、
`error_probe`、`behavior_verify`、`repeat_majority`、`decoy_check`、`replica_align`、
`adaptive_llm`、`ladder`、`functional_probe`（roadmap §3.2 全表）。
