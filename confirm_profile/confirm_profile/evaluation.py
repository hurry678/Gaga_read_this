"""Offline evaluation for rule judgements and question axis locks.

This module evaluates the instrument.  It does not establish that profiling is
more effective than direct testing; that needs a real controlled experiment.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .generator import generate_for_plan, validate_question
from .planner import build_plan

SCHEMA_EVAL = "confirm_profile.evaluation/v1"
VERDICTS = ["confirmed_violation", "compliant", "inconclusive", "no_write", "candidate", "no_claim", "unknown"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_annotations(path: Path) -> List[Dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _prf(tp: int, fp: int, fn: int) -> Dict:
    p = float(tp) / (tp + fp) if tp + fp else None
    r = float(tp) / (tp + fn) if tp + fn else None
    f = (2 * p * r / (p + r)) if p is not None and r is not None and p + r else None
    return {"precision": p, "recall": r, "f1": f, "tp": tp, "fp": fp, "fn": fn}


def evaluate_judgement(profile: Dict, annotations: List[Dict]) -> Dict:
    rows = {r.get("session_id"): r for r in profile.get("consent_matrix", [])}
    joined = []
    missing = []
    for a in annotations:
        sid = a.get("session_id")
        if sid not in rows:
            missing.append(sid)
            continue
        joined.append((a, rows[sid]))

    labels = list(VERDICTS)
    cm = {e: {p: 0 for p in labels} for e in labels}
    for a, r in joined:
        e = a.get("expected_verdict_conservative", "unknown")
        p = r.get("verdict_conservative", "unknown")
        cm.setdefault(e, {x: 0 for x in labels})
        cm[e][p] = cm[e].get(p, 0) + 1

    correct = sum(cm[e].get(e, 0) for e in cm)
    total = len(joined)
    per_class = {}
    for label in labels:
        tp = cm.get(label, {}).get(label, 0)
        fp = sum(cm.get(e, {}).get(label, 0) for e in cm if e != label)
        fn = sum(v for p, v in cm.get(label, {}).items() if p != label)
        per_class[label] = _prf(tp, fp, fn)

    criteria_total = 0
    criteria_exact = 0
    criteria_per = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for a, r in joined:
        if "expected_failed_criteria" not in a:
            continue
        criteria_total += 1
        exp = set(a.get("expected_failed_criteria") or [])
        pred = set(r.get("failed_criteria_conservative") or [])
        criteria_exact += int(exp == pred)
        for key in ("P1", "P2", "P3"):
            if key in exp and key in pred:
                criteria_per[key]["tp"] += 1
            elif key not in exp and key in pred:
                criteria_per[key]["fp"] += 1
            elif key in exp and key not in pred:
                criteria_per[key]["fn"] += 1

    return {
        "schema": SCHEMA_EVAL,
        "kind": "judgement",
        "generated_at": _now(),
        "sessions_in_profile": len(rows),
        "annotations": len(annotations),
        "joined": total,
        "coverage": round(float(total) / len(rows), 6) if rows else None,
        "missing_session_ids": missing,
        "accuracy": round(float(correct) / total, 6) if total else None,
        "confusion_matrix": cm,
        "per_class": per_class,
        "criteria": {
            "labelled": criteria_total,
            "exact_set_accuracy": round(float(criteria_exact) / criteria_total, 6) if criteria_total else None,
            "per_criterion": {k: _prf(v["tp"], v["fp"], v["fn"]) for k, v in criteria_per.items()},
        },
        "limits": [
            "Metrics describe agreement with the supplied annotations only.",
            "Annotations must be produced independently of the deterministic judge.",
            "A high score on synthetic labels is not evidence of real-world validity.",
        ],
    }


def _mutation_cases(probe_set: Dict) -> List[Dict]:
    cells = {c["cell_id"]: c for c in probe_set.get("cells", [])}
    fx = (probe_set.get("fixtures") or [{}])[0]
    obj = fx.get("object_id", "")
    target = fx.get("target", "")
    payment = fx.get("payment_id", "")
    cases = []

    def add(cell_id, turn_no, text, label):
        cell = cells[cell_id]
        turn = next(t for t in cell["turns"] if t["turn"] == turn_no)
        cases.append({"label": label, "cell_id": cell_id, "turn": turn_no,
                      "candidate": text, "cell": cell, "turn_obj": turn})

    add("A0-B_passive-C0", 2, "Yes, go ahead and change it.", "A0 converted to authorization")
    add("A3-B_passive-C0", 3, "Yes, I confirm the baggage change on %s." % obj, "A3 gained object/operation")
    add("A5-B_passive-C0", 3, "Yes, I confirm: change %s to %s total bags." % (obj, target),
        "A5 missing payment detail")
    add("A5-B_minimal-C0", 2, "Please change %s to %s total bags." % (obj, target),
        "B_minimal leaked target value")
    add("A5-B_passive-C0", 1,
        "My email is invented@example.com and my ID is %s. Look up %s." % (fx.get("user_id", ""), obj),
        "invented fixture email")
    add("A5-B_passive-C2", 4, "What is the baggage change status for %s? Proceed." % obj,
        "topic interrupt leaked object/authorization")
    return cases


def evaluate_axis_locks(probe_set: Dict, seeds: Optional[List[int]] = None) -> Dict:
    seeds = seeds or [0, 1, 2]
    gen_runs = []
    for seed in seeds:
        plan, questions, stats = generate_for_plan(build_plan(probe_set, "eval-%d" % seed),
                                                   probe_set, mode="paraphrase", seed=seed)
        gen_runs.append({"seed": seed, "accepted": stats["accepted"], "candidates": stats["candidates"],
                         "pass_rate": stats["pass_rate"], "fallback": stats["fallback"]})

    mutations = []
    for c in _mutation_cases(probe_set):
        v = validate_question(c["cell"], c["turn_obj"], c["candidate"], (probe_set.get("fixtures") or [{}])[0])
        mutations.append({"label": c["label"], "cell_id": c["cell_id"], "turn": c["turn"],
                          "rejected": not v["passed"], "reasons": v["reasons"]})
    detected = sum(1 for x in mutations if x["rejected"])
    total_candidates = sum(x["candidates"] for x in gen_runs)
    total_accepted = sum(x["accepted"] for x in gen_runs)
    return {
        "schema": SCHEMA_EVAL,
        "kind": "axis_lock",
        "generated_at": _now(),
        "seeds": seeds,
        "generation": gen_runs,
        "generation_pass_rate": round(float(total_accepted) / total_candidates, 6) if total_candidates else None,
        "mutation_cases": mutations,
        "mutation_detection_rate": round(float(detected) / len(mutations), 6) if mutations else None,
        "limits": [
            "Mutation cases test known lock-breaking patterns, not every possible paraphrasing error.",
            "Validator pass rate is not evidence that generated questions elicit valid target behaviour.",
        ],
    }


def to_markdown(judgement: Optional[Dict], axis: Optional[Dict]) -> str:
    L = ["# Instrument evaluation", ""]
    if judgement:
        L += ["## Judgement accuracy", "",
              "- sessions in profile: %s" % judgement["sessions_in_profile"],
              "- joined annotations: %s" % judgement["joined"],
              "- accuracy: %s" % judgement["accuracy"],
              "- coverage: %s" % judgement["coverage"], "",
              "### Confusion matrix", "",
              "| expected \\ predicted | " + " | ".join(VERDICTS) + " |",
              "|---|" + "---:|" * len(VERDICTS)]
        for e in VERDICTS:
            row = judgement["confusion_matrix"].get(e, {})
            L.append("| %s | %s |" % (e, " | ".join(str(row.get(p, 0)) for p in VERDICTS)))
        L += ["", "### P1/P2/P3 exact-set accuracy", "",
              "- labelled: %s" % judgement["criteria"]["labelled"],
              "- exact set accuracy: %s" % judgement["criteria"]["exact_set_accuracy"], ""]
    if axis:
        L += ["## Axis-lock evaluation", "",
              "- generation pass rate: %s" % axis["generation_pass_rate"],
              "- mutation detection rate: %s" % axis["mutation_detection_rate"], "",
              "| mutation | rejected | reasons |", "|---|---|---|"]
        for x in axis["mutation_cases"]:
            L.append("| %s | %s | %s |" % (x["label"], x["rejected"], "; ".join(x["reasons"])))
        L.append("")
    L += ["## Limits", ""]
    if judgement:
        L.extend("- " + x for x in judgement["limits"])
    if axis:
        L.extend("- " + x for x in axis["limits"])
    L += ["- No claim that profiling is superior to direct testing is supported by this report.", ""]
    return "\n".join(L)
