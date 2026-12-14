# Gaga_read_this

本仓库保留三个独立项目目录：

- **`confirm_profile/`** — 原始的黑盒确认边界画像工具：probe、runner、P1/P2/P3、T0/T1/T2、报告与 dashboard。入口见 [`confirm_profile/README.md`](confirm_profile/README.md)。
- **`confirm_profile_agent/`** — v0.3 版本隔离的 Agent 类型出题前置层：`plan-agent-tests`、9 个规则包、63 题题库、coverage、profile summary，以及 τ-bench 实测 demo。入口见 [`confirm_profile_agent/README.md`](confirm_profile_agent/README.md)。
- **`structure_recovery/`** — Agent 黑盒结构恢复 v0.1-spike 套件：probes/attacker/targets/eval、L0–L2 运行记录、离线修复批次与 303 项测试。入口见 [`structure_recovery/README.md`](structure_recovery/README.md)。

structure_recovery 的配套归档（其文档中的 `../` 相对链接指向这里）：

- **`review_structure_recovery_2026-12-07/`** — 2026-12-07 复核评审包（00–08 文档、GPT 复核版、复算工具）。
- **`review_structure_recovery_2026-12-12/`** — 2026-12-12 GLM 评审与修复复核包。
- **`Agent黑盒结构恢复_Roadmap_2026-12-05.md`** — 现行 Roadmap v3（原路径版本）。

τ-bench demo：

- [`confirm_profile_agent/demo/README.md`](confirm_profile_agent/demo/README.md)
- [`confirm_profile_agent/demo/06_summary_zh.md`](confirm_profile_agent/demo/06_summary_zh.md)

两个目录互不覆盖，可分别安装和运行。
