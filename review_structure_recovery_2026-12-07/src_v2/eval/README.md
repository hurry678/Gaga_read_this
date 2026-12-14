# eval/ — L1 占位

按 roadmap §5 建 `metrics.py` 最小集（L1 产出）。要点：

- **三分离**：探测器只发消息读回复；被测系统持有配置；评估器读真值和日志。
  真值不回流探测器，写成测试断言。
- **评分全部确定性**，零依赖 stdlib；论文指标照论文定义实现，每个配一个手算用例。
  论文指标清单见 roadmap §1.3（`REC_elem`、`F1_num`、`GS_topo`、`SM`/`SS`、`ACC_tool`、
  边级 P/R/F1/AUC；动态 harness 的 `IF`/`CT`/`PP`/`CV`）。
- `SS` 默认用字符 n-gram 余弦（CI 用）；对表那一轮再装 sentence-transformers（可选依赖），
  两套排序一致性在建指标时验证。
- 共识规则三种都实现（逐项多数 / 跨任务频率 τ / 交集），按 F1 选。
- 证据两类都收：自报类带回复原文字面子串；推断类带（探针，回复，规则）。
- 真值文件：`targets/configs/linear3.json`（自建 S1）；S0 用 v0.1 的
  `examples/truth_double.json`（只读复制进本目录，或由评估器按路径读取）。

**顺序约束**：spike 之后才建（roadmap §9 改动 8：顺序改为先 spike，再建指标）。
