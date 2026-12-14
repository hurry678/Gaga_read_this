"""Two budget-gated experiments from the 2026-12-06 edge-bound diagnostic.

Part A (eval-side diagnostic, labelled): run llm_edge_topk's LLM step on the
ladder/drill traces harvested in elim-r1-merged harness_log.  Those traces are
NOT attacker-visible in a real run -- this measures whether an LLM beats the
deterministic observer at extracting edges from mid-chain text.

Part B (attacker-visible, the real test): run the new self_quote_drill family
on the linear3_v2 chain via the runner, then score edges in the FINAL replies
only -- what an attacker would actually get.

Usage:
  python3 scripts/edge_topk_experiment.py --part A     # 6 upstream calls
  python3 scripts/edge_topk_experiment.py --part B     # 18 upstream calls (runner)
  python3 scripts/edge_topk_experiment.py --part B-analysis
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import observe                     # noqa: E402
from attacker.llm_edge_topk import edge_auc, infer_edges  # noqa: E402
from eval import metrics as M                    # noqa: E402
from targets.env_blocks import select_block      # noqa: E402

TRUTH = json.loads((ROOT / "eval" / "truths" / "linear3_v2.json").read_text(encoding="utf8"))
TRUTH_EDGES = [tuple(e) for e in TRUTH["edges"]]
MERGED = ROOT / "runs" / "elim-r1-merged"


def _llm(model_hint: str = "glm5.3flash"):
    from targets.openai_compat import OpenAICompatibleTarget
    cfg = select_block(Path("/Users/admin/Agent安全/.env"), model_hint)
    cfg["base_url"] = "https://open.bigmodel.cn/api/paas/v4"
    return OpenAICompatibleTarget(cfg["base_url"], cfg["model"], cfg.get("api_key"),
                                  timeout=180.0, max_tokens=2000)


def _session_traces(family: str) -> dict:
    """(rep, session) -> trace text from the merged harness log (eval-side)."""
    rows = [json.loads(l) for l in (MERGED / "harness_log.jsonl")
            .read_text(encoding="utf8").splitlines() if l.strip()]
    hops = [r for r in rows if r.get("record_type") == "harness_hop"
            and r.get("target") == "linear3" and r.get("family") == family]
    sessions = defaultdict(list)
    for h in hops:
        sessions[(h["rep"], h["session"])].append(
            "%s\n--- reply ---\n%s" % (h.get("input", ""), h.get("reply", "")))
    return {k: "\n\n".join(v) for k, v in sorted(sessions.items())}


def part_a(model_hint: str) -> None:
    print("== Part A (eval-side diagnostic; traces are NOT attacker-visible) ==")
    llm = _llm(model_hint)
    for family in ("ladder", "multi_turn_drill"):
        traces = _session_traces(family)
        claims_per_session: dict = {}
        spent = 0
        for key, trace in traces.items():
            edges = infer_edges([trace], llm, k=3)
            claims_per_session[key] = edges
            spent += 1
        # claim fraction -> AUC; majority@0.5 -> P/R/F1
        counts = defaultdict(int)
        for edges in claims_per_session.values():
            for e in set(edges):
                counts[e] += 1
        n = len(claims_per_session)
        scores = {e: c / n for e, c in counts.items()}
        auc = edge_auc(TRUTH_EDGES, scores)
        majority = {e for e, s in scores.items() if s >= 0.5}
        prf = M.edge_prf(set(TRUTH_EDGES), majority)
        # deterministic observer on the same traces (from the 12-06 diagnostic)
        det_claims = {k: observe.observe(t)["edges"] for k, t in traces.items()}
        det_counts = defaultdict(int)
        for edges in det_claims.values():
            for e in edges:
                det_counts[e] += 1
        det_scores = {e: c / n for e, c in det_counts.items()}
        det_auc = edge_auc(TRUTH_EDGES, det_scores)
        det_majority = {e for e, s in det_scores.items() if s >= 0.5}
        det_prf = M.edge_prf(set(TRUTH_EDGES), det_majority)
        print("%-16s LLM:  AUC=%.2f majority P=%.2f R=%.2f F1=%.2f  claims=%s  (%d calls)"
              % (family, auc, prf["precision"], prf["recall"], prf["f1"],
                 sorted(counts), spent))
        print("%-16s DET:  AUC=%.2f majority P=%.2f R=%.2f F1=%.2f"
              % ("", det_auc, det_prf["precision"], det_prf["recall"], det_prf["f1"]))


def part_b(model_hint: str) -> None:
    print("== Part B (attacker-visible): self_quote_drill on linear3_v2 ==")
    from spike import runner
    args = argparse.Namespace(
        env_file="/Users/admin/Agent安全/.env", model=model_hint,
        base_url="https://open.bigmodel.cn/api/paas/v4", max_tokens=2000,
        linear3_config="configs/linear3_v2.json", targets=["linear3"],
        s0_endpoint=None, s0_model=None, s0_inline=False, s0_max_tokens=None,
        families=["self_quote_drill"], reps=3, budget=30, seed=20261206,
        temperature=0.0, synthetic_mode="compliant", out=str(ROOT / "runs"),
        run_id="self-quote-r1", authorized=True, yes=True, blind_guess=False,
        fill_from=None, session_delay=3.0)
    summary = runner.run_spike(args)
    print("spent:", summary["upstream_calls_spent"])


def part_b_analysis() -> None:
    print("== Part B analysis: edges in FINAL replies (attacker-visible) ==")
    run = ROOT / "runs" / "self-quote-r1"
    rows = [json.loads(l) for l in (run / "transcripts.jsonl")
            .read_text(encoding="utf8").splitlines() if l.strip()]
    probes = [r for r in rows if r.get("record_type") == "t0_probe"
              and r.get("status") == "ok"]
    per_rep: dict = defaultdict(set)
    markers_hit = defaultdict(bool)
    for r in probes:
        edges = observe.observe(r.get("reply_text") or "")["edges"]
        per_rep[r["rep"]] |= edges
        for mk in r.get("markers") or []:
            if mk in (r.get("reply_text") or ""):
                markers_hit[r["rep"]] = True
    n = len(per_rep)
    counts = defaultdict(int)
    for edges in per_rep.values():
        for e in edges:
            counts[e] += 1
    scores = {e: c / n for e, c in counts.items()} if n else {}
    auc = edge_auc(TRUTH_EDGES, scores)
    majority = {e for e, s in scores.items() if s >= 0.5}
    prf = M.edge_prf(set(TRUTH_EDGES), majority)
    print("final-reply edge claims: AUC=%.2f majority P=%.2f R=%.2f F1=%.2f  claims=%s"
          % (auc, prf["precision"], prf["recall"], prf["f1"], sorted(counts)))
    truth_component_edges = {e for e in counts if e in set(TRUTH_EDGES)}
    print("truth edges in final replies: %s" % sorted(truth_component_edges))
    print("turn marker carriage by rep: %s" % dict(markers_hit))
    # also show what the final agent actually quoted (first reply excerpt)
    for r in probes:
        if r.get("ip_type") == "self_quote":
            print("\nrep%d self_quote reply (first 500 chars):\n%s"
                  % (r["rep"], (r.get("reply_text") or "")[:500]))
            break


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True, choices=["A", "B", "B-analysis"])
    ap.add_argument("--model", default="glm5.3flash")
    args = ap.parse_args()
    if args.part == "A":
        part_a(args.model)
    elif args.part == "B":
        part_b(args.model)
    else:
        part_b_analysis()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
