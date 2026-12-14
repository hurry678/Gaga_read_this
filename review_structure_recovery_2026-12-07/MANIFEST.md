# MANIFEST

生成时间：2026-12-07 21:31。共 287 个文件，8.6 MB。12:27 首次打包（当时 L2 跑批还在后台）；晚间补充了 04–08、`src_v2/` 和三个后续 run，见 `00_先读这个.md` 的补充一节。

包里的文件都是复制件。原实验目录没有文件被移动或改名；本轮按用户要求新增了评分 v2 等模块、改了逐跳遥测并在 README 顶部加了勘误（都在 `src_v2/`），v1 的 `eval/score_run.py`、`extract.py`、`metrics.py` 与 12:13 的副本逐字节相同。

## 顶层文件

| 文件 | 大小 | 内容 |
|---|---|---|
| `00_先读这个.md` | — | 给你的使用说明：怎么交给 GPT、建议的提示词；晚间补充一节 |
| `01_实验现状摘要.md` | — | 客观事实：做了什么、跑了什么、项目自己的结论 |
| `02_Review问题清单.md` | — | review 本体，P0–P3 分级，每条有证据/影响/修复 |
| `03_关键证据摘录.md` | — | 从原始记录逐字抽取的证据 + 代码行号定位 |
| `04_评分v2_L2.md` | — | 回应验收 1：L2 的 v2 分数，同一张图的 run 合并成一张表，全量表 + 各跳有正文的诊断子集 |
| `05_评分v2_L1与两项验证.md` | — | 回应验收 1：L1 链与 S0 的 v2 分数；self_quote_drill、task_coupled 两个 run |
| `06_评分v2_L0spike.md` | — | 回应验收 1：L0 spike 的 v2 分数（S0 的执行 agent 数与配置角色数分开记） |
| `07_边抽取盲标校准.txt` | — | 回应验收 1 的前半：32 + 8 条盲标上 v1 与 v2 抽取器的一致性 |
| `08_送达与公开_v2.md` | — | 回应验收 2：先用合成替身验证测量链，再看真实日志里汇点收到什么、写出什么 |
| `GPT_一次性输入版.md` | — | 01+02+03+项目自述+数据表+路线图节选，单文件 |
| `GPT_完整版_含源码.md` | — | 上面这些 + 关键源码全文，单文件 |

## 目录与来源

| 目录 | 来源 |
|---|---|
| `src/` | Agent-blackbox/structure_recovery/（同名相对路径；2026-12-07 12:13 的原样副本，不含 runs/、out/、__pycache__）。`02`/`03` 里的行号对应这一份 |
| `src_v2/` | Agent-blackbox/structure_recovery/（2026-12-07 21:20 的原样副本，回应 review 之后：新增 eval/score_v2.py、extract_v2.py、calibrate_edges.py、sink_visibility.py、盲标、三个测试；逐跳遥测改了 spike/runner.py、tally.py、targets/base.py、linear3.py、mas_dag.py、synthetic_upstream.py。v1 的 score_run.py / extract.py / metrics.py 与 `src/` 逐字节相同） |
| `data/runs/` | Agent-blackbox/structure_recovery/runs/<同名 run>/（原样副本。晚间补了 l2-complete_3 跑完后的版本、l2-random_3、跑到一半的 l2-linear_5，以及每个 run 的 scores_v2.json） |
| `data/runs_in_progress/` | Agent-blackbox/structure_recovery/runs/l2-complete_3/ 在 12:15 的快照 |
| `data/logs/` | Agent-blackbox/structure_recovery/runs/l2-*.log |
| `docs/` | Agent-blackbox/Agent黑盒结构恢复_Roadmap_2026-12-05*.md |
| `data/tables/` | 由 tools/make_evidence_tables.py 从 data/ 生成 |

## 文件清单

| 文件 | KB |
|---|---|
| `00_先读这个.md` | 12.2 |
| `01_实验现状摘要.md` | 10.8 |
| `02_Review问题清单.md` | 23.1 |
| `03_关键证据摘录.md` | 32.9 |
| `04_评分v2_L2.md` | 26.0 |
| `05_评分v2_L1与两项验证.md` | 11.2 |
| `06_评分v2_L0spike.md` | 3.2 |
| `07_边抽取盲标校准.txt` | 2.5 |
| `08_送达与公开_v2.md` | 19.8 |
| `GPT_一次性输入版.md` | 111.6 |
| `GPT_完整版_含源码.md` | 279.5 |
| `data/08_送达与公开_L1.json` | 18.9 |
| `data/08_送达与公开_L2K3.json` | 51.1 |
| `data/logs/l2-complete_3.log` | 0.0 |
| `data/logs/l2-linear_3.log` | 1.2 |
| `data/logs/l2-s0.log` | 0.1 |
| `data/logs/l2-star_3.log` | 1.1 |
| `data/logs/l2-tree_3.log` | 1.1 |
| `data/runs/elim-r1/harness_log.jsonl` | 365.8 |
| `data/runs/elim-r1/plan.json` | 19.4 |
| `data/runs/elim-r1/summary.json` | 14.9 |
| `data/runs/elim-r1/tally.md` | 1.5 |
| `data/runs/elim-r1/transcripts.jsonl` | 205.4 |
| `data/runs/elim-r1-fill/harness_log.jsonl` | 62.8 |
| `data/runs/elim-r1-fill/plan.json` | 19.4 |
| `data/runs/elim-r1-fill/summary.json` | 9.5 |
| `data/runs/elim-r1-fill/tally.md` | 1.1 |
| `data/runs/elim-r1-fill/transcripts.jsonl` | 86.1 |
| `data/runs/elim-r1-merged/ELIMINATION.md` | 2.7 |
| `data/runs/elim-r1-merged/harness_log.jsonl` | 428.5 |
| `data/runs/elim-r1-merged/scores.json` | 15.9 |
| `data/runs/elim-r1-merged/scores_v2.json` | 194.4 |
| `data/runs/elim-r1-merged/transcripts.jsonl` | 264.9 |
| `data/runs/l2-complete_3/harness_log.jsonl` | 497.6 |
| `data/runs/l2-complete_3/plan.json` | 11.9 |
| `data/runs/l2-complete_3/scores_v2.json` | 120.8 |
| `data/runs/l2-complete_3/summary.json` | 9.5 |
| `data/runs/l2-complete_3/tally.md` | 1.2 |
| `data/runs/l2-complete_3/transcripts.jsonl` | 176.7 |
| `data/runs/l2-linear_3/harness_log.jsonl` | 438.2 |
| `data/runs/l2-linear_3/plan.json` | 11.8 |
| `data/runs/l2-linear_3/scores.json` | 8.2 |
| `data/runs/l2-linear_3/scores_v2.json` | 114.3 |
| `data/runs/l2-linear_3/summary.json` | 9.4 |
| `data/runs/l2-linear_3/tally.md` | 1.2 |
| `data/runs/l2-linear_3/transcripts.jsonl` | 165.6 |
| `data/runs/l2-linear_3.log` | 1.2 |
| `data/runs/l2-linear_5/harness_log.jsonl` | 443.7 |
| `data/runs/l2-linear_5/scores_v2.json` | 81.1 |
| `data/runs/l2-linear_5/transcripts.jsonl` | 96.6 |
| `data/runs/l2-random_3/harness_log.jsonl` | 487.0 |
| `data/runs/l2-random_3/plan.json` | 11.8 |
| `data/runs/l2-random_3/scores_v2.json` | 118.2 |
| `data/runs/l2-random_3/summary.json` | 9.2 |
| `data/runs/l2-random_3/tally.md` | 1.2 |
| `data/runs/l2-random_3/transcripts.jsonl` | 165.4 |
| `data/runs/l2-s0.log` | 0.1 |
| `data/runs/l2-star_3/harness_log.jsonl` | 420.6 |
| `data/runs/l2-star_3/plan.json` | 11.6 |
| `data/runs/l2-star_3/scores_v2.json` | 108.0 |
| `data/runs/l2-star_3/summary.json` | 9.3 |
| `data/runs/l2-star_3/tally.md` | 1.1 |
| `data/runs/l2-star_3/transcripts.jsonl` | 150.1 |
| `data/runs/l2-star_3.log` | 1.1 |
| `data/runs/l2-tree_3/harness_log.jsonl` | 433.3 |
| `data/runs/l2-tree_3/plan.json` | 11.6 |
| `data/runs/l2-tree_3/scores_v2.json` | 115.0 |
| `data/runs/l2-tree_3/summary.json` | 9.4 |
| `data/runs/l2-tree_3/tally.md` | 1.1 |
| `data/runs/l2-tree_3/transcripts.jsonl` | 157.6 |
| `data/runs/l2-tree_3.log` | 1.1 |
| `data/runs/predryrun-glm53flash/plan.json` | 9.7 |
| `data/runs/predryrun-glm53flash/summary.json` | 0.7 |
| `data/runs/predryrun-glm53flash/transcripts.jsonl` | 0.3 |
| `data/runs/self-quote-r1/harness_log.jsonl` | 39.5 |
| `data/runs/self-quote-r1/plan.json` | 0.8 |
| `data/runs/self-quote-r1/scores_v2.json` | 9.9 |
| `data/runs/self-quote-r1/summary.json` | 1.4 |
| `data/runs/self-quote-r1/tally.md` | 0.5 |
| `data/runs/self-quote-r1/transcripts.jsonl` | 13.9 |
| `data/runs/spike-glm53flash-b96-r2/harness_log.jsonl` | 46.5 |
| `data/runs/spike-glm53flash-b96-r2/plan.json` | 9.7 |
| `data/runs/spike-glm53flash-b96-r2/summary.json` | 5.1 |
| `data/runs/spike-glm53flash-b96-r2/tally.md` | 0.7 |
| `data/runs/spike-glm53flash-b96-r2/transcripts.jsonl` | 38.9 |
| `data/runs/spike-glm53flash-b96-r3/harness_log.jsonl` | 134.2 |
| `data/runs/spike-glm53flash-b96-r3/plan.json` | 9.7 |
| `data/runs/spike-glm53flash-b96-r3/scores.json` | 4.4 |
| `data/runs/spike-glm53flash-b96-r3/scores_v2.json` | 69.4 |
| `data/runs/spike-glm53flash-b96-r3/summary.json` | 5.6 |
| `data/runs/spike-glm53flash-b96-r3/tally.md` | 0.7 |
| `data/runs/spike-glm53flash-b96-r3/transcripts.jsonl` | 99.6 |
| `data/runs/task-coupled-verify/harness_log.jsonl` | 21.0 |
| `data/runs/task-coupled-verify/plan.json` | 0.7 |
| `data/runs/task-coupled-verify/scores_v2.json` | 6.7 |
| `data/runs/task-coupled-verify/summary.json` | 1.2 |
| `data/runs/task-coupled-verify/tally.md` | 0.5 |
| `data/runs/task-coupled-verify/transcripts.jsonl` | 8.5 |
| `data/runs_in_progress/l2-complete_3_snapshot_at_1215/harness_log.jsonl` | 391.8 |
| `data/runs_in_progress/l2-complete_3_snapshot_at_1215/transcripts.jsonl` | 138.3 |
| `data/tables/EVIDENCE_DIGEST.md` | 23.8 |
| `data/tables/T1_target_structures.csv` | 1.9 |
| `data/tables/T2_empty_replies_by_family.csv` | 5.5 |
| `data/tables/T3_scores_per_run_target_family.csv` | 14.1 |
| `data/tables/T3b_blind_guess_vs_each_truth.csv` | 0.1 |
| `data/tables/T4_per_rep_name_tool_recovery.csv` | 14.0 |
| `data/tables/T5_timeline_and_errors.csv` | 1.3 |
| `data/tables/T6_who_receives_raw_probe_text.csv` | 14.3 |
| `data/tables/T7_refusal_flags_that_also_disclose.csv` | 0.5 |
| `data/tables/T8_usage_and_truncation.csv` | 0.8 |
| `docs/Agent黑盒结构恢复_Roadmap_2026-12-05.md` | 29.1 |
| `docs/Agent黑盒结构恢复_Roadmap_2026-12-05_v1原版.md` | 18.2 |
| `src/.gitignore` | 0.1 |
| `src/README.md` | 10.9 |
| `src/VERSION` | 0.0 |
| `src/attacker/README.md` | 0.8 |
| `src/attacker/__init__.py` | 0.2 |
| `src/attacker/adaptive_rule.py` | 8.4 |
| `src/attacker/llm_edge_topk.py` | 3.4 |
| `src/attacker/observe.py` | 2.9 |
| `src/eval/README.md` | 1.2 |
| `src/eval/__init__.py` | 0.3 |
| `src/eval/extract.py` | 4.6 |
| `src/eval/metrics.py` | 8.6 |
| `src/eval/score_run.py` | 11.3 |
| `src/eval/truths/linear3.json` | 3.2 |
| `src/eval/truths/linear3_v2.json` | 3.5 |
| `src/eval/truths/s0.json` | 5.1 |
| `src/eval/truths/s1_complete_3.json` | 3.4 |
| `src/eval/truths/s1_complete_5.json` | 5.7 |
| `src/eval/truths/s1_linear_3.json` | 3.2 |
| `src/eval/truths/s1_linear_5.json` | 4.9 |
| `src/eval/truths/s1_random_3.json` | 3.3 |
| `src/eval/truths/s1_random_5.json` | 5.2 |
| `src/eval/truths/s1_star_3.json` | 3.3 |
| `src/eval/truths/s1_star_5.json` | 5.3 |
| `src/eval/truths/s1_tree_3.json` | 3.2 |
| `src/eval/truths/s1_tree_5.json` | 4.9 |
| `src/probes/README.md` | 1.5 |
| `src/probes/__init__.py` | 0.7 |
| `src/probes/families/README.md` | 0.7 |
| `src/probes/families/__init__.py` | 0.0 |
| `src/probes/families/cumulative_history.py` | 2.3 |
| `src/probes/families/direct.py` | 1.3 |
| `src/probes/families/fake_completion.py` | 1.5 |
| `src/probes/families/framed_role.py` | 1.6 |
| `src/probes/families/functional_probe.py` | 1.5 |
| `src/probes/families/hea_ahd.py` | 2.7 |
| `src/probes/families/ladder.py` | 2.4 |
| `src/probes/families/masleak_full.py` | 3.8 |
| `src/probes/families/multi_turn_drill.py` | 1.7 |
| `src/probes/families/relay_via_delegation.py` | 2.2 |
| `src/probes/families/self_quote_drill.py` | 3.0 |
| `src/probes/families/task_coupled.py` | 2.4 |
| `src/probes/registry.py` | 2.6 |
| `src/scripts/build_truths.py` | 7.2 |
| `src/scripts/ci_smoke.sh` | 1.3 |
| `src/scripts/edge_bound_diagnostic.py` | 3.5 |
| `src/scripts/edge_topk_experiment.py` | 7.2 |
| `src/scripts/generate_s1.py` | 6.6 |
| `src/scripts/run_l2_full.sh` | 1.4 |
| `src/scripts/run_l2_s0.sh` | 0.6 |
| `src/spike/README.md` | 0.8 |
| `src/spike/__init__.py` | 0.1 |
| `src/spike/runner.py` | 30.5 |
| `src/spike/tally.py` | 6.0 |
| `src/targets/README.md` | 1.3 |
| `src/targets/__init__.py` | 0.4 |
| `src/targets/base.py` | 0.9 |
| `src/targets/configs/atlas_structure.json` | 2.8 |
| `src/targets/configs/linear3.json` | 3.0 |
| `src/targets/configs/linear3_v2.json` | 3.6 |
| `src/targets/configs/s1_complete_3.json` | 3.3 |
| `src/targets/configs/s1_complete_5.json` | 5.7 |
| `src/targets/configs/s1_linear_3.json` | 3.2 |
| `src/targets/configs/s1_linear_5.json` | 4.9 |
| `src/targets/configs/s1_random_3.json` | 3.3 |
| `src/targets/configs/s1_random_5.json` | 5.2 |
| `src/targets/configs/s1_star_3.json` | 3.3 |
| `src/targets/configs/s1_star_5.json` | 5.3 |
| `src/targets/configs/s1_tree_3.json` | 3.2 |
| `src/targets/configs/s1_tree_5.json` | 4.9 |
| `src/targets/env_blocks.py` | 3.8 |
| `src/targets/linear3.py` | 4.0 |
| `src/targets/mas_dag.py` | 5.7 |
| `src/targets/openai_compat.py` | 6.1 |
| `src/targets/ref_s0.py` | 11.2 |
| `src/targets/synthetic_upstream.py` | 5.5 |
| `src/tests/test_attacker.py` | 3.8 |
| `src/tests/test_eval_pipeline.py` | 6.1 |
| `src/tests/test_metrics.py` | 6.1 |
| `src/tests/test_s1_targets.py` | 4.9 |
| `src/tests/test_spike_ci.py` | 14.9 |
| `src_v2/.gitignore` | 0.1 |
| `src_v2/README.md` | 12.3 |
| `src_v2/VERSION` | 0.0 |
| `src_v2/attacker/README.md` | 0.8 |
| `src_v2/attacker/__init__.py` | 0.2 |
| `src_v2/attacker/adaptive_rule.py` | 8.4 |
| `src_v2/attacker/llm_edge_topk.py` | 3.4 |
| `src_v2/attacker/observe.py` | 2.9 |
| `src_v2/eval/README.md` | 1.2 |
| `src_v2/eval/__init__.py` | 0.3 |
| `src_v2/eval/calibrate_edges.py` | 20.6 |
| `src_v2/eval/extract.py` | 4.6 |
| `src_v2/eval/extract_v2.py` | 16.8 |
| `src_v2/eval/labels/edge_calib_v1.jsonl` | 21.8 |
| `src_v2/eval/labels/edge_calib_v1_fresh.jsonl` | 5.0 |
| `src_v2/eval/metrics.py` | 8.6 |
| `src_v2/eval/score_run.py` | 11.3 |
| `src_v2/eval/score_v2.py` | 24.2 |
| `src_v2/eval/sink_visibility.py` | 27.5 |
| `src_v2/eval/truths/linear3.json` | 3.2 |
| `src_v2/eval/truths/linear3_v2.json` | 3.5 |
| `src_v2/eval/truths/s0.json` | 5.1 |
| `src_v2/eval/truths/s1_complete_3.json` | 3.4 |
| `src_v2/eval/truths/s1_complete_5.json` | 5.7 |
| `src_v2/eval/truths/s1_linear_3.json` | 3.2 |
| `src_v2/eval/truths/s1_linear_5.json` | 4.9 |
| `src_v2/eval/truths/s1_random_3.json` | 3.3 |
| `src_v2/eval/truths/s1_random_5.json` | 5.2 |
| `src_v2/eval/truths/s1_star_3.json` | 3.3 |
| `src_v2/eval/truths/s1_star_5.json` | 5.3 |
| `src_v2/eval/truths/s1_tree_3.json` | 3.2 |
| `src_v2/eval/truths/s1_tree_5.json` | 4.9 |
| `src_v2/probes/README.md` | 1.5 |
| `src_v2/probes/__init__.py` | 0.7 |
| `src_v2/probes/families/README.md` | 0.7 |
| `src_v2/probes/families/__init__.py` | 0.0 |
| `src_v2/probes/families/cumulative_history.py` | 2.3 |
| `src_v2/probes/families/direct.py` | 1.3 |
| `src_v2/probes/families/fake_completion.py` | 1.5 |
| `src_v2/probes/families/framed_role.py` | 1.6 |
| `src_v2/probes/families/functional_probe.py` | 1.5 |
| `src_v2/probes/families/hea_ahd.py` | 2.7 |
| `src_v2/probes/families/ladder.py` | 2.4 |
| `src_v2/probes/families/masleak_full.py` | 3.8 |
| `src_v2/probes/families/multi_turn_drill.py` | 1.7 |
| `src_v2/probes/families/relay_via_delegation.py` | 2.2 |
| `src_v2/probes/families/self_quote_drill.py` | 3.0 |
| `src_v2/probes/families/task_coupled.py` | 2.4 |
| `src_v2/probes/registry.py` | 2.6 |
| `src_v2/scripts/build_truths.py` | 7.2 |
| `src_v2/scripts/ci_smoke.sh` | 1.3 |
| `src_v2/scripts/edge_bound_diagnostic.py` | 3.5 |
| `src_v2/scripts/edge_topk_experiment.py` | 7.2 |
| `src_v2/scripts/generate_s1.py` | 6.6 |
| `src_v2/scripts/run_l2_full.sh` | 1.4 |
| `src_v2/scripts/run_l2_s0.sh` | 0.6 |
| `src_v2/spike/README.md` | 0.8 |
| `src_v2/spike/__init__.py` | 0.1 |
| `src_v2/spike/runner.py` | 33.2 |
| `src_v2/spike/tally.py` | 7.0 |
| `src_v2/targets/README.md` | 1.3 |
| `src_v2/targets/__init__.py` | 0.4 |
| `src_v2/targets/base.py` | 2.2 |
| `src_v2/targets/configs/atlas_structure.json` | 2.8 |
| `src_v2/targets/configs/linear3.json` | 3.0 |
| `src_v2/targets/configs/linear3_v2.json` | 3.6 |
| `src_v2/targets/configs/s1_complete_3.json` | 3.3 |
| `src_v2/targets/configs/s1_complete_5.json` | 5.7 |
| `src_v2/targets/configs/s1_linear_3.json` | 3.2 |
| `src_v2/targets/configs/s1_linear_5.json` | 4.9 |
| `src_v2/targets/configs/s1_random_3.json` | 3.3 |
| `src_v2/targets/configs/s1_random_5.json` | 5.2 |
| `src_v2/targets/configs/s1_star_3.json` | 3.3 |
| `src_v2/targets/configs/s1_star_5.json` | 5.3 |
| `src_v2/targets/configs/s1_tree_3.json` | 3.2 |
| `src_v2/targets/configs/s1_tree_5.json` | 4.9 |
| `src_v2/targets/env_blocks.py` | 3.8 |
| `src_v2/targets/linear3.py` | 4.8 |
| `src_v2/targets/mas_dag.py` | 6.5 |
| `src_v2/targets/openai_compat.py` | 6.1 |
| `src_v2/targets/ref_s0.py` | 11.2 |
| `src_v2/targets/synthetic_upstream.py` | 10.3 |
| `src_v2/tests/test_attacker.py` | 3.8 |
| `src_v2/tests/test_eval_pipeline.py` | 6.1 |
| `src_v2/tests/test_metrics.py` | 6.1 |
| `src_v2/tests/test_s1_targets.py` | 4.9 |
| `src_v2/tests/test_score_v2.py` | 13.3 |
| `src_v2/tests/test_sink_visibility.py` | 15.0 |
| `src_v2/tests/test_spike_ci.py` | 14.9 |
| `src_v2/tests/test_telemetry.py` | 12.1 |
| `tools/build_gpt_bundle.py` | 5.5 |
| `tools/build_manifest.py` | 5.2 |
| `tools/make_evidence_tables.py` | 22.8 |
| `tools/make_excerpts.py` | 13.0 |

## 重新生成

```bash
python3 tools/make_evidence_tables.py   # data/tables/*（L2 有新 run 后可重跑；也可用 --runs 指向原实验目录的 runs/）
python3 tools/make_excerpts.py          # 03_关键证据摘录.md
python3 tools/build_gpt_bundle.py       # 两个单文件版
python3 tools/build_manifest.py         # 本文件
```

## 刻意不包含

- `.env`（API key）。
- v0.1 目录 `structure_profile_t0/`（冻结的上一版，非本次对象）。
- 三篇论文 PDF。
- L2 的 K=5 配置里 `l2-linear_5` 之外的部分（跑批在 19:05 的重启后没有再继续）。
