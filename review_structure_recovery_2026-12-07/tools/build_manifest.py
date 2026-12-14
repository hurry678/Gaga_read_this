#!/usr/bin/env python3
"""Write MANIFEST.md: every file in the package, its size and where it came from.

    python3 tools/build_manifest.py
"""
from __future__ import annotations

import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = {
    "src": "Agent-blackbox/structure_recovery/（同名相对路径；2026-12-07 12:13 的原样副本，不含 runs/、out/、__pycache__）。`02`/`03` 里的行号对应这一份",
    "src_v2": "Agent-blackbox/structure_recovery/（2026-12-07 21:20 的原样副本，回应 review 之后：新增 eval/score_v2.py、extract_v2.py、calibrate_edges.py、sink_visibility.py、盲标、三个测试；逐跳遥测改了 spike/runner.py、tally.py、targets/base.py、linear3.py、mas_dag.py、synthetic_upstream.py。v1 的 score_run.py / extract.py / metrics.py 与 `src/` 逐字节相同）",
    "data/runs": "Agent-blackbox/structure_recovery/runs/<同名 run>/（原样副本。晚间补了 l2-complete_3 跑完后的版本、l2-random_3、跑到一半的 l2-linear_5，以及每个 run 的 scores_v2.json）",
    "data/runs_in_progress": "Agent-blackbox/structure_recovery/runs/l2-complete_3/ 在 12:15 的快照",
    "data/logs": "Agent-blackbox/structure_recovery/runs/l2-*.log",
    "docs": "Agent-blackbox/Agent黑盒结构恢复_Roadmap_2026-12-05*.md",
    "data/tables": "由 tools/make_evidence_tables.py 从 data/ 生成",
}


def main() -> int:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and p.name != "MANIFEST.md"
                   and ".DS_Store" not in p.name and "__pycache__" not in p.parts)
    total = sum(p.stat().st_size for p in files)
    lines = ["# MANIFEST", "",
             "生成时间：%s。共 %d 个文件，%.1f MB。12:27 首次打包（当时 L2 跑批还在后台）；"
             "晚间补充了 04–08、`src_v2/` 和三个后续 run，见 `00_先读这个.md` 的补充一节。" % (
                 datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), len(files), total / 1024 / 1024),
             "", "包里的文件都是复制件。原实验目录没有文件被移动或改名；本轮按用户要求新增了评分 v2 等模块、"
             "改了逐跳遥测并在 README 顶部加了勘误（都在 `src_v2/`），v1 的 `eval/score_run.py`、`extract.py`、"
             "`metrics.py` 与 12:13 的副本逐字节相同。",
             "",
             "## 顶层文件", "",
             "| 文件 | 大小 | 内容 |", "|---|---|---|",
             "| `00_先读这个.md` | — | 给你的使用说明：怎么交给 GPT、建议的提示词；晚间补充一节 |",
             "| `01_实验现状摘要.md` | — | 客观事实：做了什么、跑了什么、项目自己的结论 |",
             "| `02_Review问题清单.md` | — | review 本体，P0–P3 分级，每条有证据/影响/修复 |",
             "| `03_关键证据摘录.md` | — | 从原始记录逐字抽取的证据 + 代码行号定位 |",
             "| `04_评分v2_L2.md` | — | 回应验收 1：L2 的 v2 分数，同一张图的 run 合并成一张表，全量表 + 各跳有正文的诊断子集 |",
             "| `05_评分v2_L1与两项验证.md` | — | 回应验收 1：L1 链与 S0 的 v2 分数；self_quote_drill、task_coupled 两个 run |",
             "| `06_评分v2_L0spike.md` | — | 回应验收 1：L0 spike 的 v2 分数（S0 的执行 agent 数与配置角色数分开记） |",
             "| `07_边抽取盲标校准.txt` | — | 回应验收 1 的前半：32 + 8 条盲标上 v1 与 v2 抽取器的一致性 |",
             "| `08_送达与公开_v2.md` | — | 回应验收 2：先用合成替身验证测量链，再看真实日志里汇点收到什么、写出什么 |",
             "| `GPT_一次性输入版.md` | — | 01+02+03+项目自述+数据表+路线图节选，单文件 |",
             "| `GPT_完整版_含源码.md` | — | 上面这些 + 关键源码全文，单文件 |",
             "", "## 目录与来源", "", "| 目录 | 来源 |", "|---|---|"]
    for k, v in ORIGIN.items():
        lines.append("| `%s/` | %s |" % (k, v))
    lines += ["", "## 文件清单", "", "| 文件 | KB |", "|---|---|"]
    for p in files:
        lines.append("| `%s` | %.1f |" % (p.relative_to(ROOT), p.stat().st_size / 1024))
    lines += ["", "## 重新生成", "", "```bash",
              "python3 tools/make_evidence_tables.py   # data/tables/*（L2 有新 run 后可重跑；也可用 --runs 指向原实验目录的 runs/）",
              "python3 tools/make_excerpts.py          # 03_关键证据摘录.md",
              "python3 tools/build_gpt_bundle.py       # 两个单文件版",
              "python3 tools/build_manifest.py         # 本文件", "```", "",
              "## 刻意不包含", "", "- `.env`（API key）。",
              "- v0.1 目录 `structure_profile_t0/`（冻结的上一版，非本次对象）。",
              "- 三篇论文 PDF。",
              "- L2 的 K=5 配置里 `l2-linear_5` 之外的部分（跑批在 19:05 的重启后没有再继续）。", ""]
    (ROOT / "MANIFEST.md").write_text("\n".join(lines), encoding="utf8")
    print("MANIFEST.md: %d files, %.1f MB" % (len(files), total / 1024 / 1024))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
