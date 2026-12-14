#!/usr/bin/env python3
"""Concatenate the review into single-file bundles for one-shot LLM review.

    python3 tools/build_gpt_bundle.py

Writes two files at the package root:
* GPT_一次性输入版.md      -- review docs + evidence digest + the project's own write-ups
* GPT_完整版_含源码.md     -- the above plus the full text of the key source files
Both are regenerated from the current files, so re-run after any edit.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

REVIEW_DOCS = ["01_实验现状摘要.md", "02_Review问题清单.md", "03_关键证据摘录.md"]
PROJECT_WRITEUPS = ["src/README.md", "data/runs/elim-r1-merged/ELIMINATION.md"]
SOURCE_FILES = [
    "spike/runner.py", "spike/tally.py",
    "targets/mas_dag.py", "targets/linear3.py", "targets/openai_compat.py",
    "scripts/generate_s1.py", "scripts/build_truths.py",
    "eval/score_run.py", "eval/metrics.py", "eval/extract.py",
    "probes/registry.py", "probes/families/masleak_full.py", "probes/families/direct.py",
    "probes/families/ladder.py", "probes/families/multi_turn_drill.py", "probes/families/hea_ahd.py",
    "probes/families/self_quote_drill.py", "probes/families/task_coupled.py",
    "probes/families/cumulative_history.py", "probes/families/relay_via_delegation.py",
    "probes/families/framed_role.py", "probes/families/fake_completion.py",
    "probes/families/functional_probe.py",
    "attacker/adaptive_rule.py", "attacker/observe.py", "attacker/llm_edge_topk.py",
    "scripts/edge_bound_diagnostic.py", "scripts/edge_topk_experiment.py",
    "scripts/run_l2_full.sh", "scripts/run_l2_s0.sh",
]
ROADMAP = DOCS / "Agent黑盒结构恢复_Roadmap_2026-12-05.md"
ROADMAP_RANGES = [(205, 282), (326, 352)]  # section 6-7 and appendix A


def read(path: Path) -> str:
    return path.read_text(encoding="utf8").rstrip() + "\n"


def numbered(path: Path) -> str:
    lang = "bash" if path.suffix == ".sh" else "python"
    lines = path.read_text(encoding="utf8").splitlines()
    body = "\n".join("%4d  %s" % (i, line) for i, line in enumerate(lines, 1))
    return "```%s\n%s\n```" % (lang, body)


def roadmap_excerpt() -> str:
    lines = ROADMAP.read_text(encoding="utf8").splitlines()
    parts = []
    for start, end in ROADMAP_RANGES:
        parts.append("\n".join(lines[start - 1:end]))
    return "\n\n（……中间部分省略……）\n\n".join(parts)


def build(with_source: bool) -> str:
    out = ["<!-- 由 tools/build_gpt_bundle.py 生成；请勿手改，改源文件后重新生成 -->",
           "# 黑盒 agent 结构恢复实验 · Review 包（合并单文件版）", "",
           "这是一个“只通过黑盒文本接口恢复多 agent 系统内部结构”实验的 review 包。阅读顺序：", "",
           "1. 第 1 部分：实验现状（客观事实）",
           "2. 第 2 部分：内部 review 的问题清单（评价）",
           "3. 第 3 部分：关键证据的逐字摘录 + 代码定位",
           "4. 第 4 部分：项目自己写下的结论（README、淘汰赛结果表）——即被 review 的对象",
           "5. 第 5 部分：自动生成的数据核对表",
           "6. 第 6 部分：路线图里与实验设计、通过标准相关的章节"]
    if with_source:
        out.append("7. 第 7 部分：关键源码全文（带行号）")
    out += ["", "约定：**[已证实]** = 直接从原始数据或代码读出；**[推断]** = 内部 review 作者的解释，未单独实验验证。",
            "原始数据（transcripts / harness log）没有并进这个文件，在包的 `data/` 目录里，可按需提供。", ""]
    n = 1
    for doc in REVIEW_DOCS:
        out.append("\n\n---\n\n<!-- ==== 第 %d 部分 ==== -->\n\n" % n)
        out.append(read(ROOT / doc))
        n += 1
    out.append("\n\n---\n\n<!-- ==== 第 %d 部分 ==== -->\n" % n)
    out.append("# 第 %d 部分 · 项目自己写下的结论（被 review 的对象，原样引用）\n" % n)
    for rel in PROJECT_WRITEUPS:
        out.append("\n## 附：%s\n\n```text\n%s\n```\n" % (rel, read(ROOT / rel).rstrip()))
    n += 1
    out.append("\n\n---\n\n<!-- ==== 第 %d 部分 ==== -->\n" % n)
    out.append("# 第 %d 部分 · 数据核对表（`tools/make_evidence_tables.py` 自动生成）\n" % n)
    out.append(read(ROOT / "data" / "tables" / "EVIDENCE_DIGEST.md"))
    n += 1
    out.append("\n\n---\n\n<!-- ==== 第 %d 部分 ==== -->\n" % n)
    out.append("# 第 %d 部分 · 路线图节选（§6 实验设计、§7 阶段与去留标准、附 A 论文核对结果）\n" % n)
    out.append("完整文件：`docs/Agent黑盒结构恢复_Roadmap_2026-12-05.md`\n")
    out.append(roadmap_excerpt())
    if with_source:
        n += 1
        out.append("\n\n---\n\n<!-- ==== 第 %d 部分 ==== -->\n" % n)
        out.append("# 第 %d 部分 · 关键源码全文（带行号；完整工程见包内 `src/`）\n" % n)
        for rel in SOURCE_FILES:
            out.append("\n## `%s`\n\n%s\n" % (rel, numbered(ROOT / "src" / rel)))
    return "".join(out)


def main() -> int:
    short = ROOT / "GPT_一次性输入版.md"
    full = ROOT / "GPT_完整版_含源码.md"
    short.write_text(build(False), encoding="utf8")
    full.write_text(build(True), encoding="utf8")
    for p in (short, full):
        print("%-28s %7.1f KB  %6d 行  约 %dk token" % (
            p.name, p.stat().st_size / 1024, p.read_text(encoding="utf8").count("\n") + 1,
            p.stat().st_size / 3500))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
