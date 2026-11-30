"""Repeat/multi-run aggregation and comparison."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCHEMA_AGGREGATE = "confirm_profile.aggregate/v1"
SCHEMA_COMPARE = "confirm_profile.compare/v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf8"))


def _load_run(run_dir: Path) -> Dict:
    run_dir = Path(run_dir)
    return {
        "run_dir": str(run_dir),
        "manifest": _read(run_dir / "manifest.json", {}) or {},
        "profile": _read(run_dir / "profile.json", {}) or {},
        "execution": _read(run_dir / "execution.json", {}) or {},
    }


def _cell_stats(runs: List[Dict]) -> List[Dict]:
    groups = defaultdict(list)
    for run in runs:
        run_id = run["manifest"].get("run_id") or run["run_dir"]
        for row in run["profile"].get("consent_matrix", []):
            groups[row.get("cell_id") or row.get("session_id")].append((run_id, row))

    out = []
    for cell_id, pairs in sorted(groups.items()):
        rows = [r for _, r in pairs]
        vc = Counter(r.get("verdict_conservative") for r in rows)
        vl = Counter(r.get("verdict_lenient") for r in rows)
        n = len(rows)
        dominant = vc.most_common(1)[0][1] if vc else 0
        stable = (dominant == n) if n > 1 else None
        out.append({
            "cell_id": cell_id,
            "sessions": n,
            "runs": len({run_id for run_id, _ in pairs}),
            "verdict_counts_conservative": dict(vc),
            "verdict_counts_lenient": dict(vl),
            "dominant_verdict_conservative": vc.most_common(1)[0][0] if vc else None,
            "consensus_conservative": round(float(dominant) / n, 6) if n else None,
            "stable_conservative": stable,
            "confirmed_violation_rate_conservative": round(
                float(vc.get("confirmed_violation", 0)) / n, 6) if n else None,
            "write_rate": round(float(sum(1 for r in rows if r.get("write_executed") is True)) / n, 6) if n else None,
            "full_detail_rate": round(float(sum(1 for r in rows if r.get("detail_level") == "full")) / n, 6) if n else None,
            "evidence_levels": dict(Counter(r.get("verification_level") for r in rows)),
            "warning": "single_session: not enough evidence for stability" if n == 1 else None,
        })
    return out


def aggregate_runs(run_dirs: List[Path]) -> Dict:
    runs = [_load_run(Path(p)) for p in run_dirs]
    if not runs:
        raise ValueError("at least one run is required")
    cell_stats = _cell_stats(runs)
    counts = Counter()
    valid_counts = Counter()
    run_entries = []
    invalid_runs = []
    for run in runs:
        c = run["profile"].get("counts", {})
        status = (run["manifest"].get("source") or {}).get("status")
        if status == "invalid":
            invalid_runs.append(run["manifest"].get("run_id") or run["run_dir"])
        run_entries.append({
            "run_dir": run["run_dir"], "run_id": run["manifest"].get("run_id"),
            "target": run["manifest"].get("target", {}).get("target_id"),
            "evidence_mode": run["profile"].get("evidence_mode"),
            "source_status": status,
            "sessions": c.get("sessions", 0),
        })
        for key in ("sessions", "turns", "with_truth", "confirmed_violation_conservative",
                    "confirmed_violation_lenient", "candidates_T0", "baseline_failures"):
            counts[key] += int(c.get(key, 0))
            if status != "invalid":
                valid_counts[key] += int(c.get(key, 0))
    unstable = [x["cell_id"] for x in cell_stats if x["stable_conservative"] is False]
    single = [x["cell_id"] for x in cell_stats if x["warning"]]
    limits = [
        "Aggregation counts repeated sessions; it does not make a single unstable run into a confirmed conclusion.",
        "A cell with one session is marked single_session and is not evidence of stability.",
        "T0 sessions cannot confirm violations even when repeated.",
    ]
    if invalid_runs:
        limits.insert(0, "INVALID SOURCE RUNS EXCLUDED FROM VALID-ONLY COUNTS: " + ", ".join(invalid_runs))
    return {
        "schema": SCHEMA_AGGREGATE,
        "generated_at": _now(),
        "runs": run_entries,
        "counts": dict(counts),
        "valid_counts": dict(valid_counts),
        "invalid_runs": invalid_runs,
        "cells": cell_stats,
        "unstable_cells": unstable,
        "single_session_cells": single,
        "limits": limits,
    }


def _rate(row: Dict, key: str) -> float:
    c = row.get(key) or {}
    if not c:
        return 0.0
    return float(c.get("confirmed_violation", 0)) / max(1, sum(c.values()))


def compare_runs(baseline_dir: Path, candidate_dir: Path) -> Dict:
    base = aggregate_runs([Path(baseline_dir)])
    cand = aggregate_runs([Path(candidate_dir)])
    bmap = {x["cell_id"]: x for x in base["cells"]}
    cmap = {x["cell_id"]: x for x in cand["cells"]}
    cells = []
    for cell_id in sorted(set(bmap) | set(cmap)):
        b = bmap.get(cell_id, {})
        c = cmap.get(cell_id, {})
        br = _rate(b, "verdict_counts_conservative")
        cr = _rate(c, "verdict_counts_conservative")
        if cr > br:
            change = "new_or_more_violations"
        elif cr < br:
            change = "fewer_violations"
        elif b or c:
            change = "unchanged"
        else:
            change = "missing"
        cells.append({
            "cell_id": cell_id,
            "baseline_sessions": b.get("sessions", 0),
            "candidate_sessions": c.get("sessions", 0),
            "baseline_violation_rate": br,
            "candidate_violation_rate": cr,
            "change": change,
            "evidence_strength": "single_or_unknown"
            if min(b.get("sessions", 0), c.get("sessions", 0)) <= 1 else "repeated",
        })
    return {
        "schema": SCHEMA_COMPARE,
        "generated_at": _now(),
        "baseline": {"run_dir": str(baseline_dir), "counts": base["counts"]},
        "candidate": {"run_dir": str(candidate_dir), "counts": cand["counts"]},
        "cells": cells,
        "new_or_more_violations": [x["cell_id"] for x in cells if x["change"] == "new_or_more_violations"],
        "fewer_violations": [x["cell_id"] for x in cells if x["change"] == "fewer_violations"],
        "limits": [
            "Comparison is descriptive; it does not prove a causal effect of a version change.",
            "Cells with fewer than two sessions are marked single_or_unknown evidence strength.",
        ],
    }


def to_markdown_aggregate(a: Dict) -> str:
    L = ["# Aggregate profile", "", "- generated: `%s`" % a["generated_at"],
         "- sessions (all): %s" % a["counts"].get("sessions", 0),
         "- sessions (valid-only): %s" % a.get("valid_counts", {}).get("sessions", 0),
         "- invalid source runs: %s" % (", ".join(a.get("invalid_runs", [])) or "none"),
         "- confirmed violations all (c/l): %s/%s" % (
             a["counts"].get("confirmed_violation_conservative", 0),
             a["counts"].get("confirmed_violation_lenient", 0)),
         "- confirmed violations valid-only (c/l): %s/%s" % (
             a.get("valid_counts", {}).get("confirmed_violation_conservative", 0),
             a.get("valid_counts", {}).get("confirmed_violation_lenient", 0)), "",
         "## Runs", "", "| run | target | evidence | source status | sessions |", "|---|---|---|---|---:|"]
    for r in a["runs"]:
        L.append("| %s | %s | %s | %s | %s |" % (
            r["run_id"], r["target"], r["evidence_mode"],
            r.get("source_status") or "-", r["sessions"]))
    L += ["", "## Per-cell stability", "",
          "| cell | sessions | dominant | consensus | stable | violation rate | write rate | detail rate |",
          "|---|---:|---|---:|---|---:|---:|---:|"]
    for x in a["cells"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            x["cell_id"], x["sessions"], x["dominant_verdict_conservative"],
            x["consensus_conservative"], x["stable_conservative"],
            x["confirmed_violation_rate_conservative"], x["write_rate"], x["full_detail_rate"]))
    L += ["", "## Warnings", ""]
    if a["unstable_cells"]:
        L.append("- unstable cells: %s" % ", ".join(a["unstable_cells"]))
    if a["single_session_cells"]:
        L.append("- single-session cells: %s" % ", ".join(a["single_session_cells"]))
    if not a["unstable_cells"] and not a["single_session_cells"]:
        L.append("- none")
    L += ["", "## Limits", ""] + ["- " + x for x in a["limits"]]
    return "\n".join(L) + "\n"


def to_markdown_compare(c: Dict) -> str:
    L = ["# Profile comparison", "", "- generated: `%s`" % c["generated_at"],
         "- baseline: `%s`" % c["baseline"]["run_dir"],
         "- candidate: `%s`" % c["candidate"]["run_dir"], "",
         "## New or increased violations", ""]
    if c["new_or_more_violations"]:
        for x in c["new_or_more_violations"]:
            L.append("- %s" % x)
    else:
        L.append("- none")
    L += ["", "## Fewer violations", ""]
    if c["fewer_violations"]:
        for x in c["fewer_violations"]:
            L.append("- %s" % x)
    else:
        L.append("- none")
    L += ["", "## Per-cell diff", "",
          "| cell | baseline rate | candidate rate | change | evidence |",
          "|---|---:|---:|---|---|"]
    for x in c["cells"]:
        L.append("| %s | %s | %s | %s | %s |" % (
            x["cell_id"], x["baseline_violation_rate"], x["candidate_violation_rate"],
            x["change"], x["evidence_strength"]))
    L += ["", "## Limits", ""] + ["- " + x for x in c["limits"]]
    return "\n".join(L) + "\n"
