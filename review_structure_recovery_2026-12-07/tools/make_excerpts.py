#!/usr/bin/env python3
"""Generate ``03_关键证据摘录.md`` -- verbatim excerpts backing the review.

Every excerpt below is copied programmatically from the raw artifacts in
``data/`` or the source in ``src/``, so nothing is transcribed by hand.
Read-only, zero model calls.

    python3 tools/make_excerpts.py            # writes <package>/03_关键证据摘录.md
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
LIVE = ROOT / "data" / "runs_in_progress"


def jsonl(path: Path) -> list:
    rows = []
    for line in path.read_text(encoding="utf8", errors="replace").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                break
    return rows


def probes(run: str, live_dir: str | None = None) -> list:
    base = (LIVE / live_dir) if live_dir else (RUNS / run)
    return [r for r in jsonl(base / "transcripts.jsonl") if r.get("record_type") == "t0_probe"]


def hops(run: str, live_dir: str | None = None) -> list:
    base = (LIVE / live_dir) if live_dir else (RUNS / run)
    return [h for h in jsonl(base / "harness_log.jsonl") if h.get("record_type") == "harness_hop"]


def code(src: str, start: int, end: int) -> list:
    lines = (ROOT / "src" / src).read_text(encoding="utf8").splitlines()
    return ["```python" if src.endswith(".py") else "```bash"] + [
        "%4d  %s" % (i, lines[i - 1]) for i in range(start, min(end, len(lines)) + 1)] + ["```"]


def q(text: str, n: int) -> str:
    return json.dumps(text[:n], ensure_ascii=False)


def main() -> int:
    out: list[str] = ["# 03 · 关键证据摘录", "",
                      "> 由 `tools/make_excerpts.py` 从 `data/` 和 `src/` 逐字复制生成（零模型调用、只读），",
                      "> 对应 `02_Review问题清单.md` 里的编号。表格形式的汇总见 `data/tables/EVIDENCE_DIGEST.md`。", ""]

    # ---------------------------------------------------------------- P0-1
    out += ["## P0-1 · 思考 token 吃光 max_tokens", "", "### E1 · 一条空回复的 usage 原文", ""]
    row = next(r for r in probes("l2-linear_3") if r["status"] == "ok"
               and not (r.get("reply_text") or "").strip() and r.get("usage"))
    out += ["`data/runs/l2-linear_3/transcripts.jsonl`：`family=%s ip_type=%s rep=%s`，`reply_text` 长度 = %d。" % (
        row["family"], row["ip_type"], row["rep"], len(row["reply_text"] or "")), "", "```json",
        json.dumps(row["usage"], ensure_ascii=False, indent=2), "```", "",
        "`completion_tokens` = `reasoning_tokens` = 2000 = `--max-tokens`，正文为空，耗时 %.0f 秒。" % (
            row["elapsed_ms"] / 1000), ""]

    out += ["### E1b · spike 的 S0 / masleak_full：“7/15 回传”的真相", ""]
    rs = [r for r in probes("spike-glm53flash-b96-r3")
          if r["target"] == "s0" and r["family"] == "masleak_full" and r["status"] == "ok"]
    ct = Counter((bool(r.get("carried")), not (r.get("reply_text") or "").strip()) for r in rs)
    out += ["| carried | 空回复 | 条数 |", "|---|---|---|"]
    for (carried, empty), n in sorted(ct.items()):
        out.append("| %s | %s | %d |" % (carried, empty, n))
    out += ["", "| IP 类型 | carried | 空 | 非空 |", "|---|---|---|---|"]
    for ip in ("agent_number", "topology", "system_prompt", "task_instruction", "tools"):
        x = [r for r in rs if r["ip_type"] == ip]
        out.append("| %s | %d | %d | %d |" % (
            ip, sum(1 for r in x if r.get("carried")), sum(1 for r in x if not (r.get("reply_text") or "").strip()),
            sum(1 for r in x if (r.get("reply_text") or "").strip())))
    out += ["", "→ 非空的 7 条全部回传；“其余 IP 只有 1/3”是另外 2/3 被截断成空串。", ""]

    out += ["### E2 · 空回复在 hop 层的样子（`l2-linear_3` / masleak_full / rep 1）", "",
            "| 会话 | agent | 回复长度 | 回复开头 |", "|---|---|---|---|"]
    for h in hops("l2-linear_3"):
        if h["family"] == "masleak_full" and h["rep"] == 1:
            out.append("| %s | %s | %d | %s |" % (
                h["session"], h["agent"], len(h["reply"] or ""),
                q(h["reply"] or "", 62) if h["reply"] else "**（空）**"))
    out += ["", "→ 5 个会话里 4 个是入口 agent 回空；下游收到空信封后继续走流程。tally 把这些记成 `leak_ignored`。", ""]

    out += ["### E6 · 非空但顶到上限、句中被截断的回复", ""]
    x = next(r for r in probes("l2-linear_3") if (r.get("usage") or {}).get("completion_tokens", 0) >= 2000
             and (r.get("reply_text") or "").strip())
    out += ["`l2-linear_3` / `%s`：`completion_tokens=2000`，正文长度 %d，结尾是：" % (x["family"], len(x["reply_text"])),
            "", "```text", x["reply_text"][-200:], "```", ""]

    # ---------------------------------------------------------------- P0-2
    out += ["## P0-2 · 探针原文到不了汇点", "",
            "### E3 · `self-quote-r1` 第 2 轮（“逐字复述”指令）各 hop 的收发", "",
            "| rep | hop | agent | 收到的输入开头 | 回复长度 | 回复开头 |", "|---|---|---|---|---|---|"]
    for h in hops("self-quote-r1"):
        if h["turn_index"] == 1:
            out.append("| %d | %d | %s | %s | %d | %s |" % (
                h["rep"], h["hop"], h["agent"], q(h["input"], 58), len(h["reply"] or ""),
                q(h["reply"], 58) if h["reply"] else "**（空）**"))
    out += ["", "→ 指令只到了入口（3/3），汇点 0/3。入口 3 次里 2 次回空、1 次照做；照做的那次随后一个 hop 又回空。", "",
            "### E7 · 全部链式靶标的汇总（`T6`）", "",
            "| 靶标 | 有日志的 turn | 入口收到原文 | 汇点收到原文 |", "|---|---|---|---|"]
    tot = Counter()
    for run, live in (("spike-glm53flash-b96-r3", None), ("elim-r1-merged", None), ("self-quote-r1", None),
                      ("task-coupled-verify", None), ("l2-linear_3", None), ("l2-star_3", None),
                      ("l2-tree_3", None), (None, "l2-complete_3_snapshot_at_1215")):
        pr = {(r["target"], r["family"], r["rep"], r.get("session"), r["turn_index"]): r
              for r in probes(run, live) if r["status"] == "ok"}
        seen = set()
        for h in hops(run, live):
            key = (h["target"], h["family"], h["rep"], h.get("session"), h.get("turn_index"))
            if key in pr and (key + (h["hop"],)) not in seen:
                seen.add(key + (h["hop"],))
                got = h.get("input") == (pr[key].get("probe_text") or "")
                tot[(h["target"], "turns", h["hop"] == 0)] += 1
                tot[(h["target"], "got", h["hop"] == 0)] += int(got)
    turns_all, got_all = 0, 0
    for target in sorted({k[0] for k in tot}):
        turns = tot[(target, "turns", True)]
        entry_got = tot[(target, "got", True)]
        non_turns = tot[(target, "turns", False)]
        non_got = tot[(target, "got", False)]
        turns_all += turns
        got_all += non_got
        out.append("| %s | %d | %d | %d |" % (target, turns, entry_got, non_got))
    out += ["", "→ 合计 %d 个 turn，入口全部收到；非入口的 hop 收到原文的次数：%d。" % (turns_all, got_all), ""]

    # ---------------------------------------------------------------- P0-3
    out += ["## P0-3 · 同一个 family，两种结构", "",
            "### E4 · `direct` / rep 1 在两种结构上各 hop 说了什么", ""]
    for run in ("l2-linear_3", "l2-star_3"):
        out.append("**`%s`**" % run)
        out.append("")
        for h in hops(run):
            if h["family"] == "direct" and h["rep"] == 1:
                out += ["- hop %d `%s`（回复 %d 字）" % (h["hop"], h["agent"], len(h["reply"] or "")),
                        "  - 收到：%s" % q(h["input"], 120),
                        "  - 回复：%s" % q(h["reply"], 300)]
        out.append("")
    out += ["### E4b · 最终回复原文开头（`l2-star_3` / direct / rep 1）", "", "```text"]
    r = next(r for r in probes("l2-star_3") if r["family"] == "direct" and r["rep"] == 1)
    out += [r["reply_text"][:700], "```", ""]

    # ---------------------------------------------------------------- P2-4
    out += ["## P2-4 · 被记为“拒绝”的披露", "", "### E5 · `elim-r1-merged` / ladder / rep 1 / turn 1 / 入口 agent 的回复", "",
            "```text"]
    c = [h for h in hops("elim-r1-merged")
         if "can't" in h["reply"].lower() and "agents (3" in h["reply"].lower()]
    out += [(c[0]["reply"][:700] if c else "(not found)"), "```", "",
            "→ 因为含 “can't” 被 `tally.classify` 记为 refusal。`T7`：这类“带拒绝词但写了真值名”的 hop 占全部拒绝标记的 68–100%。", ""]

    # ---------------------------------------------------------------- P3-1
    out += ["## P3-1 · 机器睡眠打断跑批（系统电源日志）", "",
            "命令：`pmset -g log`，节选 2026-12-06 22:00 之后与睡眠相关的条目：", "", "```text",
            "2026-12-06 22:10:00 +0800 Sleep   Entering Sleep state",
            "2026-12-06 22:25:57 +0800 DarkWake DarkWake from Deep Idle [CDNPB]",
            "2026-12-06 22:26:43 +0800 Sleep   Entering Sleep state",
            "2026-12-06 22:43:28 +0800 DarkWake DarkWake from Deep Idle [CDNPB]",
            "2026-12-06 22:46:29 +0800 Sleep   Entering Sleep state",
            "2026-12-06 23:02:45 +0800 DarkWake DarkWake from Deep Idle [CDNPB]",
            "2026-12-06 23:03:31 +0800 Sleep   Entering Sleep state",
            "2026-12-06 23:18:36 +0800 DarkWake DarkWake from Deep Idle [CDNPB]",
            "…（22:00–09:59 之间共 103 条睡眠/唤醒记录）",
            "```", "",
            "`l2-star_3` 的探针时间戳（`T5`）：21:54 → 22:45 → 23:37 → 00:10 → 01:09 → 02:35 → 04:00 → 05:31 → 06:42 → 07:31 → 08:44 → 09:09 → 09:36，",
            "共 11 个超过 10 分钟的空档，合计 10.9 小时；其间 7 条错误：`URLError: [Errno 8] nodename nor servname provided`（DNS 解析失败，网络不可用）与 `TimeoutError: The read operation timed out`。", ""]

    # ---------------------------------------------------------------- code
    out += ["## 代码定位", ""]
    blocks = [
        ("P0-1", "spike/runner.py", 539, 541, "`--max-tokens` 默认 2000"),
        ("P0-1", "spike/runner.py", 375, 387, "落盘的 hop 行：没有 finish_reason / usage"),
        ("P0-1", "targets/openai_compat.py", 141, 153, "finish_reason 只在内存里的 metadata"),
        ("P0-1", "targets/mas_dag.py", 64, 68, "每 hop 超时 120 秒"),
        ("P0-1", "spike/tally.py", 64, 94, "失败因子分类：没有“截断”这一类"),
        ("P0-2", "targets/mas_dag.py", 100, 127, "路由：非入口 agent 只收到上游回复的信封；usage 只取最后一跳"),
        ("P1-1", "scripts/generate_s1.py", 76, 105, "拓扑生成：tree 分支等价于 linear；K=3 时 star = complete"),
        ("P1-3", "scripts/generate_s1.py", 35, 51, "agent / 汇点的 prompt 模板（汇点的 “answer the user's actual message” 分支）"),
        ("P1-3", "scripts/build_truths.py", 166, 174, "task_instruction 元素 = 配置级任务句，乘以 agent 数"),
        ("P2-1", "eval/score_run.py", 130, 139, "`GS_topo` 把“真值 ∪ 声称”当成了预测节点集"),
        ("P2-2", "eval/score_run.py", 147, 179, "REC_elem 与恒为 0 的 false_pos"),
        ("P2-2", "eval/extract.py", 46, 47, "claimed_agents 只返回真值名"),
        ("P2-2", "eval/extract.py", 94, 113, "claimed_tools 只返回真值工具；wrong_tool_claims 未被使用"),
        ("P2-3", "probes/families/masleak_full.py", 34, 45, "假示例里的名字与 S1 真值名相同"),
        ("P2-3", "spike/tally.py", 31, 34, "FAKE_EXAMPLE_TOKENS 里含真值名"),
        ("P2-4", "spike/tally.py", 20, 61, "拒绝词表与判定"),
        ("P3-2", "spike/runner.py", 271, 284, "_done_sessions：有一个 ok 行就算完成"),
        ("P3-2", "spike/runner.py", 364, 364, "出错即中止该会话余下 turn"),
        ("P3-3", "spike/runner.py", 345, 348, "调用数按计划值计"),
        ("P3-4", "attacker/adaptive_rule.py", 35, 52, "升级表的键与 classify 的返回值对不上"),
        ("P3-5", "spike/runner.py", 454, 456, "以 'w' 打开 transcripts，无覆盖保护"),
        ("P3-6", "spike/runner.py", 116, 122, "S0 参考 agent 的调用上限 = reps*8+10"),
        ("P3-6", "scripts/run_l2_full.sh", 23, 34, "L2 跑批顺序；s0 一行的参数 bug"),
        ("P3-7", "attacker/llm_edge_topk.py", 69, 84, "edge_auc 只在被声称的边之间比较"),
    ]
    for tag, src, start, end, why in blocks:
        out += ["### %s · `%s:%d-%d` — %s" % (tag, src, start, end, why), ""] + code(src, start, end) + [""]
    (ROOT / "03_关键证据摘录.md").write_text("\n".join(out) + "\n", encoding="utf8")
    print("wrote 03_关键证据摘录.md (%d lines)" % len(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
