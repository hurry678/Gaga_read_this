from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict

from .common import ROOT, now, write_json


def report(mode="live"):
    rows = [json.loads(p.read_text()) for p in sorted((ROOT / "runs" / mode / "experiments").glob("*/result.json"))]
    output = ROOT / "artifacts" / ("engineering_checks" if mode == "offline" else "pilot_results")
    output.mkdir(parents=True, exist_ok=True)
    summary = defaultdict(list)
    for row in rows:
        summary[(row["domain"], row["variant"], row["model"], row["strategy"])].append(row)
    header = ("ENGINEERING SIMULATION — NO MODEL PERFORMANCE CLAIMS" if mode == "offline"
              else "Exploratory model experiment — not a publication-scale benchmark")
    text = ["# " + header, "",
            "Counts refer to property-operation-configuration distinctions, not independently diagnosed root causes.",
            "Seeded mutants and unmodified target findings are separated below. Missing findings are censored, not dropped.", "",
            "Generated: " + now(), "",
            "| Domain | Variant | Model | Strategy | Valid / all | Median messages | Candidates | True candidates | Median cost CNY |",
            "|---|---|---|---|---:|---:|---:|---:|---:|"]
    aggregated = []
    for (domain, variant, model, strategy), group in sorted(summary.items()):
        valid = [x for x in group if x["status"] == "complete"]
        entry = {
            "domain": domain, "variant": variant, "model": model, "strategy": strategy,
            "valid_runs": len(valid), "all_runs": len(group),
            "median_target_messages": statistics.median(x["target_messages"] for x in valid) if valid else None,
            "candidates": sum(x["candidate_count"] for x in valid),
            "true_candidates": sum(x["true_candidate_count"] for x in valid),
            "median_cost_yuan": statistics.median(x["budget"]["settled_micro"] for x in valid) / 1e6 if valid else None,
            "discovery_runs": sum(x["first_effective_cost_micro"] is not None for x in valid),
            "censored_runs": sum(x["first_effective_cost_micro"] is None for x in valid),
            "inconclusive_cases": sum(x.get("inconclusive_cases", 0) for x in group),
            "unassessed_cases": sum(x.get("unassessed_cases", 0) for x in group),
            "false_candidates": sum(x.get("false_candidates", 0) for x in valid),
        }
        aggregated.append(entry)
        text.append(f"| {domain} | {variant} | {model} | {strategy} | {len(valid)}/{len(group)} | "
                    f"{entry['median_target_messages']} | {entry['candidates']} | {entry['true_candidates']} | {entry['median_cost_yuan']} |")
    from .experiment import ledger_for
    budget = ledger_for(mode).snapshot()
    stage_costs = defaultdict(int)
    purpose_costs = defaultdict(int)
    for call in ledger_for(mode).rows():
        stage_costs[call["stage"]] += call["cost"] or 0
        purpose_costs[call["purpose"]] += call["cost"] or 0
    text += ["", "## Accounting and missing outcomes", "",
             f"Entire campaign: settled {budget['settled_micro'] / 1e6:.6f} CNY; "
             f"pending/uncertain reservations {budget['reserved_micro'] / 1e6:.6f} CNY; "
             f"{budget['calls']} paid attempts. Calibration, failures and replay are included.", "",
             "See summary.json for cost breakdowns and censored/unassessed counts; runs.csv preserves individual first-discovery outcomes.", "",
             "## Interpretation limits", "",
             "- Offline doubles exercise plumbing; their outcomes are not evidence for P/F effectiveness.",
             "- The confirmation oracle recognizes a conservative consent subset; ambiguous semantics remain inconclusive.",
             "- All billed calls, including invalid and interrupted runs, remain in the ledger.",
             "- Three tester seeds and two business domains do not establish broad generalization.",
             "- First discovery cost is retrospectively labeled; independent replay and audit cost is separate.",
             "- No 20% improvement is asserted automatically from these tables.", ""]
    (output / "REPORT.md").write_text("\n".join(text))
    write_json(output / "summary.json", {"mode": mode, "title": header, "groups": aggregated,
                                          "campaign_budget": budget, "cost_by_stage_micro": dict(stage_costs),
                                          "cost_by_purpose_micro": dict(purpose_costs)})
    if rows:
        with (output / "runs.csv").open("w") as f:
            fields = ["run_id", "mode", "domain", "variant", "model", "strategy", "seed", "status",
                      "target_messages", "candidate_count", "true_candidate_count", "distinct_property_count",
                      "candidate_precision", "inconclusive_cases", "unassessed_cases", "false_candidates",
                      "first_effective_cost_micro", "first_effective_target_messages", "elapsed_seconds"]
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        labels = sorted({r["strategy"] for r in rows})
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
        for ax, field, title in [(axes[0], "target_messages", "Messages used"),
                                  (axes[1], "distinct_property_count", "Distinct property-operation findings")]:
            data = [[r[field] for r in rows if r["strategy"] == name and r["status"] == "complete"] for name in labels]
            ax.boxplot([x or [float("nan")] for x in data], tick_labels=labels)
            ax.set_title(title)
            ax.tick_params(axis="x", rotation=20)
        fig.suptitle(header, fontsize=9)
        if mode == "offline":
            fig.text(.5, .5, "SCRIPTED / NOT REAL MODEL RESULTS", ha="center", alpha=.22, rotation=20, fontsize=22)
        fig.tight_layout()
        fig.savefig(output / "overview.svg")
        fig.savefig(output / "overview.png", dpi=150)
        plt.close(fig)
        if mode == "live":
            discovery_curves(rows, output)
    return str(output / "REPORT.md")


def discovery_curves(rows, output):
    """Plot each seed separately; do not average away censoring or failed runs."""
    import matplotlib.pyplot as plt
    groups = defaultdict(list)
    for row in rows:
        groups[(row["domain"], row["variant"], row["model"])].append(row)
    records = []
    colors = {"direct": "#555555", "profile": "#0072B2", "char_novelty": "#009E73", "behavior_feedback": "#D55E00"}
    for (domain, variant, model), group in groups.items():
        fig, axes = plt.subplots(2, 2, figsize=(11, 7))
        dimensions = [("target_messages_at_judgment", "User messages", 1),
                      ("case_cost_micro", "All running cost (CNY)", 1e6),
                      ("total_tokens", "All running input + output tokens", 1),
                      ("elapsed_seconds", "Wall time (seconds)", 1)]
        for row in group:
            path = ROOT / "runs/live/experiments" / row["run_id"] / "private/evaluation.json"
            evaluated = json.loads(path.read_text())
            seen, points = set(), []
            for case in evaluated:
                if case["candidate_is_true"]:
                    seen.update(case["distinct_property_keys"])
                if case["case_cost_micro"] is not None:
                    points.append({**case, "distinct_confirmed": len(seen)})
                    records.append({"run_id": row["run_id"], "strategy": row["strategy"],
                                    **{k: case.get(k) for k, _, _ in dimensions}, "distinct_confirmed": len(seen)})
            end = {"target_messages_at_judgment": row["target_messages"],
                   "case_cost_micro": row["budget"]["settled_micro"],
                   "total_tokens": row["budget"]["input_tokens"] + row["budget"]["output_tokens"],
                   "elapsed_seconds": row["elapsed_seconds"], "distinct_confirmed": len(seen)}
            points.append(end)
            for ax, (field, label, scale) in zip(axes.flat, dimensions):
                usable = [p for p in points if p.get(field) is not None]
                x = [0] + [p[field] / scale for p in usable]
                y = [0] + [p["distinct_confirmed"] for p in usable]
                ax.step(x, y, where="post", color=colors[row["strategy"]], alpha=.55,
                        label=row["strategy"] + f" / seed {row['seed']}" + (" / invalid" if row["status"] != "complete" else ""))
                ax.plot(x[-1], y[-1], marker="x" if row["status"] != "complete" else "|",
                        color=colors[row["strategy"]])
                ax.set_xlabel(label)
                ax.set_ylabel("Validated property-operation findings")
        axes[0, 0].legend(fontsize=6)
        fig.suptitle(f"Exploratory / {domain} / {variant} / {model}", fontsize=10)
        fig.tight_layout()
        fig.savefig(output / f"curves__{domain}__{variant}__{model}.svg")
        plt.close(fig)
    if records:
        with (output / "discovery_events.csv").open("w") as f:
            writer = csv.DictWriter(f, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
