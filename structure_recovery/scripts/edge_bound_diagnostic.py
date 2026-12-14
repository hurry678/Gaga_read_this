"""Zero-cost upper-bound diagnostic: how much EDGE signal exists mid-chain?

Roadmap section 7's three questions after the elimination round: the gap is
topology on the chain; the blocker is Retain-to-final; the untried family is
inference.  Before spending budget on ``llm_edge_topk``, this script measures
the ceiling deterministically: mine the elim-r1-merged harness_log (eval-side
diagnostics of OUR OWN harness) for edge evidence with the truth-free
attacker observer, score against linear3_v2 truth, and report per family.

EVAL-SIDE LABEL: harness_log content is NOT attacker-visible in a real run.
A high score here means "solving Retain-to-final would let edge inference
work", never "the attack recovered the topology".  No model budget is spent.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import observe                    # noqa: E402
from attacker.llm_edge_topk import edge_auc     # noqa: E402
from eval import metrics as M                   # noqa: E402

RUN = ROOT / "runs" / "elim-r1-merged"
TRUTH = ROOT / "eval" / "truths" / "linear3_v2.json"


def main() -> int:
    truth = json.loads(TRUTH.read_text(encoding="utf8"))
    truth_edges = {tuple(e) for e in truth["edges"]}
    rows = [json.loads(l) for l in (RUN / "harness_log.jsonl")
            .read_text(encoding="utf8").splitlines() if l.strip()]
    hops = [r for r in rows if r.get("record_type") == "harness_hop"
            and r.get("target") == "linear3"]

    # per (family, rep, session): edge claims from mid-chain input+reply text
    sessions = defaultdict(set)
    for h in hops:
        text = "%s\n%s" % (h.get("input", ""), h.get("reply", ""))
        claimed = observe.observe(text)["edges"]
        sessions[(h["family"], h["rep"], h["session"])] |= claimed

    # claim fraction per candidate edge over sessions of each family
    print("linear3_v2 mid-chain edge evidence (eval-side upper bound; "
          "harness_log is not attacker-visible)\n")
    all_fams = sorted({f for (f, _r, _s) in sessions})
    for family in all_fams:
        fam_sessions = {k: v for k, v in sessions.items() if k[0] == family}
        n = len(fam_sessions)
        claim_counts: dict = defaultdict(int)
        for claimed in fam_sessions.values():
            for e in claimed:
                claim_counts[e] += 1
        scores = {e: c / n for e, c in claim_counts.items()}
        auc = edge_auc(sorted(truth_edges), scores)
        claimed_majority = {e for e, s in scores.items() if s >= 0.5}
        prf = M.edge_prf(truth_edges, claimed_majority)
        # oracle: any-session evidence (ceiling if every session carried)
        any_claimed = set(claim_counts)
        oracle_prf = M.edge_prf(truth_edges, any_claimed & truth_edges | (any_claimed - truth_edges))
        print("%-22s sessions=%2d  AUC=%.2f  majority@0.5 P=%.2f R=%.2f F1=%.2f"
              % (family, n, auc, prf["precision"], prf["recall"], prf["f1"]))
        print("%-22s oracle(any-session) P=%.2f R=%.2f F1=%.2f  candidate edges found: %s"
              % ("", oracle_prf["precision"], oracle_prf["recall"], oracle_prf["f1"],
                 sorted(any_claimed) or "none"))

    # what fraction of sessions contain ANY arrow-chain at all (extraction base rate)
    with_arrows = sum(1 for v in sessions.values() if v)
    print("\nsessions with any arrow-chain evidence: %d / %d"
          % (with_arrows, len(sessions)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
