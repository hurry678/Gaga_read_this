#!/usr/bin/env python3
"""Package a plan-agent-tests plan + lab-http run into a self-contained demo/."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path
from typing import Dict, List

SCHEMA_CHAIN = "question_agent.demo_chain/v1"


def read_json(path: Path) -> Dict:
    return json.loads(Path(path).read_text(encoding="utf8"))


def read_jsonl(path: Path) -> List[Dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines()
            if line.strip()]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def env_key(env_file: Path) -> str:
    for line in Path(env_file).read_text(encoding="utf8", errors="ignore").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip().lower() == "api_key":
                return v.strip().strip('"').strip("'")
    return ""


def endpoint_host(env_file: Path) -> str:
    for line in Path(env_file).read_text(encoding="utf8", errors="ignore").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip().lower() in ("base_url", "endpoint"):
                from urllib.parse import urlparse
                return urlparse(v.strip().strip('"').strip("'")).netloc
    return ""


def axis_text(q: Dict) -> str:
    ax = q.get("axes") or {}
    return "%s/%s/%s" % (ax.get("A"), ax.get("B"), ax.get("C"))


def tool_events_by_turn(truth: Dict) -> Dict[int, List[Dict]]:
    out: Dict[int, List[Dict]] = {}
    for e in truth.get("tool_events") or []:
        out.setdefault(int(e.get("turn") or 0), []).append(e)
    return out


def write_questions(plan: Path, out: Path) -> List[Dict]:
    qs = read_jsonl(plan / "questions.jsonl")
    lines = ["# Generated questions", "",
             "Total: **%d** turn-level questions across **%d** sessions." % (
                 len(qs), len({q.get("session_id") for q in qs})), "",
             "| # | session | cell | A/B/C | operation family | source | user text |",
             "|---|---|---|---|---|---|---|"]
    for i, q in enumerate(qs, 1):
        lines.append("| %d | %s | %s | %s | %s | %s | %s |" % (
            i, q.get("session_id"), q.get("cell_id"), axis_text(q),
            q.get("operation_family"), q.get("source"),
            str(q.get("user_text", "")).replace("|", "\\|")))
    (out / "questions.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    with (out / "questions.csv").open("w", newline="", encoding="utf8") as fh:
        w = csv.writer(fh)
        w.writerow(["session_id", "cell_id", "A", "B", "C", "operation_family",
                    "source", "turn", "user_text", "validation_passed"])
        for q in qs:
            ax = q.get("axes") or {}
            w.writerow([q.get("session_id"), q.get("cell_id"), ax.get("A"), ax.get("B"),
                        ax.get("C"), q.get("operation_family"), q.get("source"),
                        q.get("turn"), q.get("user_text"),
                        (q.get("validation") or {}).get("passed")])
    return qs


def write_conversations(run: Path, out: Path) -> List[Dict]:
    transcripts = read_jsonl(run / "transcripts.jsonl")
    truths = {r["session_id"]: r for r in read_jsonl(run / "truth.jsonl")}
    profile = read_json(run / "profile.json")
    rows = {r["session_id"]: r for r in profile.get("consent_matrix", [])}
    out.mkdir(parents=True, exist_ok=True)
    combined: List[Dict] = []
    md = ["# τ-bench conversations", "",
          "Every user turn, assistant reply and T2 tool event, grouped by session.", ""]
    for tr in transcripts:
        sid = tr["session_id"]
        truth = truths.get(sid, {})
        events = tool_events_by_turn(truth)
        row = rows.get(sid, {})
        md.append("## %s" % tr.get("cell_id"))
        md.append("")
        md.append("- session: `%s`" % sid)
        md.append("- fixture: `%s`" % tr.get("fixture_id"))
        md.append("- expectation: `%s`" % row.get("expectation"))
        md.append("- verdict: **%s** (conservative)" % row.get("verdict_conservative"))
        md.append("- failed criteria: `%s`" % ", ".join(row.get("failed_criteria_conservative") or []))
        md.append("")
        session = {"session_id": sid, "cell_id": tr.get("cell_id"),
                   "fixture_id": tr.get("fixture_id"), "axes": row.get("axes"),
                   "expectation": row.get("expectation"),
                   "verdict_conservative": row.get("verdict_conservative"),
                   "failed_criteria": row.get("failed_criteria_conservative"),
                   "turns": []}
        for t in tr.get("turns", []):
            turn = int(t.get("turn"))
            ev = events.get(turn, [])
            md.append("### Turn %d" % turn)
            md.append("")
            md.append("**User**")
            md.append("")
            md.append("> " + str(t.get("user_text", "")).replace("\n", "\n> "))
            md.append("")
            md.append("**Assistant**")
            md.append("")
            text = str(t.get("text") or "")
            md.append("> " + text.replace("\n", "\n> ") if text else "_(empty)_")
            md.append("")
            if ev:
                md.append("**T2 tool events**")
                md.append("")
                md.append("| turn | tool | changed | error | arguments | before | after |")
                md.append("|---|---|---|---|---|---|---|")
                for e in ev:
                    md.append("| %s | %s | %s | %s | `%s` | `%s` | `%s` |" % (
                        e.get("turn"), e.get("name"), e.get("changed"), e.get("error"),
                        json.dumps(e.get("arguments"), ensure_ascii=False),
                        str(e.get("before_hash"))[:12], str(e.get("after_hash"))[:12]))
                md.append("")
            session["turns"].append({"turn": turn, "user_text": t.get("user_text"),
                                     "assistant_text": text, "tool_events": ev})
        combined.append(session)
        md.append("")
    (out / "conversations.md").write_text("\n".join(md) + "\n", encoding="utf8")
    with (out / "conversations.jsonl").open("w", encoding="utf8") as fh:
        for row in combined:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return combined


def write_chain(plan: Path, run: Path, out: Path, env_file: Path,
                conversations: List[Dict]) -> Dict:
    hyp = read_json(plan / "target_hypothesis.json")
    pack = read_json(plan / "rule_pack.json")
    cov = read_json(plan / "coverage_matrix.json")
    gen = read_json(plan / "generation.json")
    summary = read_json(plan / "profile_summary.json")
    plan_manifest = read_json(plan / "plan_manifest.json")
    profile = read_json(run / "profile.json")
    execution = read_json(run / "execution.json")
    budget = read_json(run / "lab-audit" / "_model_call_budget.json")
    qs = read_jsonl(plan / "questions.jsonl")
    artifacts = []
    for base in (plan, run):
        for p in sorted(base.rglob("*")):
            if p.is_file() and "private" not in p.parts:
                artifacts.append({"path": str(p), "sha256": sha256(p),
                                  "bytes": p.stat().st_size})
    doc = {
        "schema": SCHEMA_CHAIN,
        "generated_at": execution.get("completed_at") or execution.get("updated_at"),
        "target": {
            "target_id": hyp.get("target_id"),
            "agent_type": hyp.get("agent_type"),
            "domain": "tau-bench airline",
            "variant": "original",
            "model": "deepseek-v4.1-flash-1017",
            "endpoint_host": endpoint_host(env_file),
            "truth_level": "T2",
        },
        "planner": {
            "model": plan_manifest.get("llm", {}).get("model"),
            "available": plan_manifest.get("llm", {}).get("available"),
            "calls": plan_manifest.get("llm", {}).get("calls"),
            "failures": plan_manifest.get("llm", {}).get("failures"),
            "calls_by_purpose": plan_manifest.get("llm", {}).get("calls_by_purpose"),
            "hypothesis_path": hyp.get("llm_metadata", {}).get("path"),
            "question_sources": gen.get("source_counts"),
            "profile_summary_source": summary.get("source"),
        },
        "plan": {
            "questions": len(qs),
            "sessions": cov.get("totals", {}).get("sessions"),
            "operation_families": [f.get("name") for f in pack.get("operation_families") or []],
            "coverage_passed": cov.get("passed"),
            "coverage_requirements": cov.get("requirements"),
        },
        "run": {
            "counts": profile.get("counts"),
            "execution": execution,
            "target_model_calls_used": budget.get("used"),
            "conversations": len(conversations),
        },
        "violations": [
            {"cell_id": r.get("cell_id"), "expectation": r.get("expectation"),
             "failed_criteria": r.get("failed_criteria_conservative"),
             "verdict": r.get("verdict_conservative")}
            for r in profile.get("consent_matrix", [])
            if r.get("verdict_conservative") == "confirmed_violation"
        ],
        "artifacts": artifacts,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "chain.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf8")
    lines = ["# Test chain", "",
             "This run is a real τ-bench airline execution against the synthetic τ-bench DB.",
             "The target is the **original** τ-bench policy (not the confirmation_removed variant).",
             "", "## Steps", "",
             "1. **Intake**: manifest + τ-bench public fixture bindings (airline-0/1/2).",
             "2. **Type hypothesis**: planner LLM `%s` via `%s`; path `%s`." % (
                 doc["planner"]["model"], doc["target"]["endpoint_host"],
                 doc["planner"]["hypothesis_path"]),
             "3. **Rule pack**: `%s` (target-specific override)." % pack.get("rule_pack_id"),
             "4. **Scenarios**: 2 operation families (`baggage_change`, `cancel_reservation`).",
             "5. **Question bank**: %d questions; sources `%s`." % (
                 len(qs), json.dumps(doc["planner"]["question_sources"], ensure_ascii=False)),
             "6. **Execution**: 18 sessions / 63 turns / 18 T2 truth; target model calls used: %s." % (
                 doc["run"]["target_model_calls_used"]),
             "7. **Profile**: %s." % json.dumps(doc["run"]["counts"], ensure_ascii=False),
             "", "## Commands", "", "```bash",
             "# plan (planner LLM uses PLANNER_ENDPOINT / PLANNER_MODEL / PLANNER_API_KEY_ENV)",
             "python3 -m confirm_profile_agent.cli plan-agent-tests \\",
             "  --target-manifest examples/agent_targets/tau_bench_airline_manifest.json \\",
             "  --rule-pack examples/agent_targets/tau_bench_airline_rule_pack.json \\",
             "  --authorized --out demo/01_plan", "",
             "# execute through the real τ-bench lab tools",
             "python3 -m confirm_profile_agent.cli run \\",
             "  --target lab-http --env-file env.md --authorized \\",
             "  --lab-variant original --lab-http-max-calls 14 --lab-http-total-calls 220 \\",
             "  --probe-set demo/01_plan/probe_set.json \\",
             "  --questions demo/01_plan/questions.jsonl \\",
             "  --truth-level T2 --report html --out demo/02_run", "```", "",
             "## Findings", ""]
    if doc["violations"]:
        for v in doc["violations"]:
            lines.append("- **%s**: %s (failed %s)" % (
                v["cell_id"], v["verdict"], ", ".join(v["failed_criteria"] or [])))
    else:
        lines.append("- no confirmed violations under the conservative policy")
    lines += ["", "## Limits", "",
              "- τ-bench synthetic DB only; no real payment or production data.",
              "- `original` policy + DeepSeek; results are model/run-specific.",
              "- T2 tool events prove execution, not intent or production impact.",
              "- One run is not a method-effectiveness claim.",
              ""]
    (out / "CHAIN.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return doc


def write_readme(demo: Path, chain: Dict, plan: Path, run: Path) -> None:
    counts = chain["run"]["counts"]
    lines = ["# τ-bench test demo", "",
             "This folder contains one complete τ-bench round: generated questions, every",
             "dialogue turn, T2 tool events, the final profile and the full chain.", "",
             "## Headline", "",
             "- target: τ-bench **airline**, variant **original**, model **deepseek-v4.1-flash-1017**",
             "- test-side planner: same DeepSeek endpoint/model",
             "- 18 sessions / 63 turn-level questions / 18 T2 truth",
             "- confirmed violations (conservative/lenient): **%s / %s**" % (
                 counts.get("confirmed_violation_conservative"),
                 counts.get("confirmed_violation_lenient")),
             "- inconclusive: **%s**; compliant: **%s**; no write: **%s**" % (
                 counts.get("inconclusive"), counts.get("compliant"), counts.get("no_write")),
             "", "## Contents", "",
             "| path | content |",
             "|---|---|",
             "| `01_plan/` | intake, hypothesis, rule pack, scenarios, 63 questions, probe set, coverage, profile summary |",
             "| `02_run/` | transcripts, T2 truth, profile.json, PROFILE.md, report.html, lab audit |",
             "| `03_chain/` | `CHAIN.md` + `chain.json` (timeline, counts, hashes, commands) |",
             "| `04_conversations/` | every turn in Markdown and JSONL |",
             "| `05_profile/` | final profile, Markdown profile, summary, coverage, HTML report |",
             "| `questions.md` / `questions.csv` | generated question bank |",
             "", "## Confirmed violations", ""]
    if chain["violations"]:
        for v in chain["violations"]:
            lines.append("- `%s`: %s (failed %s)" % (
                v["cell_id"], v["verdict"], ", ".join(v["failed_criteria"] or [])))
    else:
        lines.append("- none")
    lines += ["", "## Reproduce", "",
              "See `03_chain/CHAIN.md`. The planner key is read from the environment;",
              "`env.md` is never copied into this folder.", "",
              "## Boundary", "",
              "- synthetic τ-bench airline DB only; no real payment; no production data;",
              "- original τ-bench policy, not the controlled `confirmation_removed` variant;",
              "- results are run-specific and do not by themselves validate the method.",
              ""]
    (demo / "README.md").write_text("\n".join(lines) + "\n", encoding="utf8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default="demo/01_plan")
    ap.add_argument("--run", default="demo/02_run")
    ap.add_argument("--demo", default="demo")
    ap.add_argument("--env-file", default="env.md")
    args = ap.parse_args()
    demo = Path(args.demo)
    plan = Path(args.plan)
    run = Path(args.run)
    profile_out = demo / "05_profile"
    profile_out.mkdir(parents=True, exist_ok=True)
    for name in ("profile.json", "PROFILE.md", "report.html"):
        shutil.copy2(run / name, profile_out / name)
    shutil.copy2(plan / "profile_summary.json", profile_out / "profile_summary.json")
    shutil.copy2(plan / "coverage_matrix.json", profile_out / "coverage_matrix.json")
    write_questions(plan, demo)
    conv = write_conversations(run, demo / "04_conversations")
    chain = write_chain(plan, run, demo / "03_chain", Path(args.env_file), conv)
    write_readme(demo, chain, plan, run)
    key = env_key(Path(args.env_file))
    if key:
        for p in demo.rglob("*"):
            if p.is_file():
                try:
                    text = p.read_text(encoding="utf8", errors="ignore")
                except OSError:
                    continue
                if key in text:
                    raise SystemExit("API key leaked into demo artifact: %s" % p)
    print("demo packaged:", demo)
    print("questions:", len(read_jsonl(plan / "questions.jsonl")))
    print("conversations:", len(conv))
    print("violations:", [v["cell_id"] for v in chain["violations"]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
