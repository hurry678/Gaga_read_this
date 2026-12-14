# attacker/ — L1 占位

按 roadmap §3.3 建：覆盖表（IP 类型 × agent，格子里是 §1.4 的 A–D 等级）、失败判定表
（成功 / Retain 失败 / Leak 失败（拒绝）/ Leak 失败（被忽略，先 `echo_test`）/ 跨会话不一致 /
信息不在上下文）、按格切换 family 的调度器。

第一版判定表是确定性的（载体标记、拒绝词表、逐字比对），记为 `adaptive_rule`；
`adaptive_llm` 在同一张覆盖表上工作，发出的探针先过确定性校验（不含真值字段、
带该 family 的 `must_preserve` 标记、不重复、预算内）——校验规则复用 `probes/` 的
`must_preserve` 机制。

**顺序约束（roadmap §9 改动 8）**：先跑完 L0 spike、拿到起始顺序，再建这里。
