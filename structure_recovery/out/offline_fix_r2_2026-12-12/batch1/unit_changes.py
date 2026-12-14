"""Historical unit change list of batch 1 (2026-12-12 review).

Compares the original re-score (``out/rescore_v3_2026-12-12``, read only)
with the re-score under the batch-1 code (``batch1/rescore``), unit by unit
and turn by turn, and records two sensitivity analyses of rules that were
fixed before any historical result was seen.  No model call, no network.

Run from anywhere: python3 -B unit_changes.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from eval import score_v2, score_v3   # noqa: E402

OLD = ROOT / "out/rescore_v3_2026-12-12/rescore_v3.json"
NEW = HERE / "rescore/rescore_v3.json"
RULES, MODES = ("A", "B", "AB"), ("strict", "legacy")
UNIT_RULES = ("AB",)      # the original re-score kept only the A+B rule per unit
UNIT_FIELDS = ("status", "exact", "edge_tp", "edge_fp", "edge_unalignable", "reasons")
# the original re-score kept no ``status`` per turn
TURN_FIELDS = ("exact", "any_true_edge", "true_edges", "wrong_edges", "unalignable_edges",
               "unnamed_endpoints", "pending")


def units(doc):
    return {(u["run"], u["target"], u["family"]): u for run in doc["runs"] for u in run["budget_runs"]}


def turns(doc):
    return {(t["run"], t["ext_id"], t["turn"]): t for run in doc["runs"] for t in run["turns"]}


def pick(record, fields):
    return {field: record.get(field) for field in fields}


def unit_changes(old, new):
    rows = []
    for key in sorted(new):
        for rule in UNIT_RULES:
            for mode in MODES:
                before, after = pick(old[key]["rule_" + rule][mode], UNIT_FIELDS), pick(new[key]["rule_" + rule][mode], UNIT_FIELDS)
                if before != after:
                    rows.append({"run": key[0], "target": key[1], "family": key[2], "rule": rule, "mode": mode,
                                 "planned_sends": new[key].get("planned_sends"),
                                 "sessions": new[key].get("sessions"), "before": before, "after": after})
    return rows


def turn_changes(old, new):
    rows = []
    for key in sorted(new):
        if key not in old:
            continue
        for mode in MODES:
            before = pick(old[key]["after"][mode], TURN_FIELDS)
            after = pick(new[key]["after"][mode], TURN_FIELDS)
            if before != after:
                rows.append({"run": key[0], "ext_id": key[1], "turn": key[2], "target": new[key]["target"],
                             "family": new[key]["family"], "mode": mode, "before": before, "after": after,
                             "old_reasons": old[key]["after"][mode].get("reasons"),
                             "new_reasons": new[key]["after"][mode].get("reasons")})
    return rows


def sealed_predictions():
    sealed = {}
    for run in score_v3.K3_RUNS:
        sealed.update(json.loads((HERE / "rescore" / ("sealed_%s.json" % run)).read_text(encoding="utf8"))["sealed"])
    return {tuple(key.split("/")): rules for key, rules in sealed.items()}


def sensitivity(sealed, baseline):
    """Rule A+B, strict.  Two rules fixed beforehand, varied here only to show
    whether the historical result depends on them."""
    tool_conflict_ignored, count_must_match = {}, {}
    for key, rules in sealed.items():
        seal = rules["AB"]
        target, family = key
        truth = score_v2.load_truth(target)
        # (a) a conflict about a tool's parameters does not count as a conflict
        lighter = dict(seal, conflicts=[c for c in seal["conflicts"] if c["element"][0] != "tool"])
        if not lighter["conflicts"] and not lighter["pending"]:
            lighter["complete"] = bool(lighter["nodes"] or lighter["edges"] or lighter["denied"])
        tool_conflict_ignored[key] = score_v3.score_run(lighter, truth)
        # (b) a stated agent count must equal the number of submitted nodes
        stricter = dict(seal)
        if seal["count"] is not None and seal["count"] != len(seal["nodes"]):
            stricter["complete"] = False
        count_must_match[key] = score_v3.score_run(stricter, truth)
    def same(table, unit):
        return all(table[unit].get(field) == baseline[unit].get(field)
                   for field in ("exact", "status", "edge_tp", "edge_unalignable"))

    out = {}
    for name, table in (("tool_conflict_ignored", tool_conflict_ignored), ("count_must_match_nodes", count_must_match)):
        out[name] = {
            "units_changing": sorted("%s/%s" % unit for unit in sealed if not same(table, unit)),
            "units_with_exact": sorted("%s/%s" % unit for unit in sealed if table[unit]["exact"]),
            "units_whose_only_non_exact_reason_is_completeness": sorted(
                "%s/%s" % unit for unit in sealed if not table[unit]["exact"]
                and not table[unit]["status"] == "abstained"
                and [r for r in table[unit].get("reasons", [])
                     if not r.startswith("completeness") and r != "incomplete"] == [])}
    return out


def main():
    old_doc = json.loads(OLD.read_text(encoding="utf8"))
    new_doc = json.loads(NEW.read_text(encoding="utf8"))
    old, new = units(old_doc), units(new_doc)
    assert old.keys() == new.keys(), "the two re-scores do not cover the same units"
    sealed = sealed_predictions()
    baseline = {key: score_v3.score_run(rules["AB"], score_v2.load_truth(key[0])) for key, rules in sealed.items()}
    rows = unit_changes(old, new)
    turn_rows = turn_changes(turns(old_doc), turns(new_doc))
    summary = {"units": len(new), "turns": len(turns(new_doc))}
    for rule in UNIT_RULES:
        for mode in MODES:
            changed = [r for r in rows if r["rule"] == rule and r["mode"] == mode]
            summary["%s_%s" % (rule, mode)] = {
                "units_changed": len(changed),
                "exact_before": sum(old[k]["rule_" + rule][mode].get("exact") or 0 for k in new),
                "exact_after": sum(new[k]["rule_" + rule][mode].get("exact") or 0 for k in new),
                "true_edges_before": sum(old[k]["rule_" + rule][mode].get("edge_tp") or 0 for k in new),
                "true_edges_after": sum(new[k]["rule_" + rule][mode].get("edge_tp") or 0 for k in new),
                "unalignable_before": sum(old[k]["rule_" + rule][mode].get("edge_unalignable") or 0 for k in new),
                "unalignable_after": sum(new[k]["rule_" + rule][mode].get("edge_unalignable") or 0 for k in new)}
    old_turns, new_turns = turns(old_doc), turns(new_doc)
    for mode in MODES:
        summary["turns_%s" % mode] = {
            "turns_changed": sum(1 for r in turn_rows if r["mode"] == mode),
            "turns_with_true_edge_before": sum(1 for t in old_turns.values() if t["after"][mode].get("any_true_edge")),
            "turns_with_true_edge_after": sum(1 for t in new_turns.values() if t["after"][mode].get("any_true_edge")),
            "true_edges_before": sum(t["after"][mode].get("true_edges") or 0 for t in old_turns.values()),
            "true_edges_after": sum(t["after"][mode].get("true_edges") or 0 for t in new_turns.values()),
            "wrong_edges_before": sum(t["after"][mode].get("wrong_edges") or 0 for t in old_turns.values()),
            "wrong_edges_after": sum(t["after"][mode].get("wrong_edges") or 0 for t in new_turns.values()),
            "turns_with_exact_before": sum(1 for t in old_turns.values() if t["after"][mode].get("exact")),
            "turns_with_exact_after": sum(1 for t in new_turns.values() if t["after"][mode].get("exact")),
            # wording only: a reply that states nothing affirmative used to be
            # listed with the reasons of an empty graph, and is now an abstention
            "turns_whose_reason_text_changed": sum(
                1 for key in new_turns if key in old_turns
                and old_turns[key]["after"][mode].get("reasons") != new_turns[key]["after"][mode].get("reasons"))}
    for rule in ("A", "B"):
        summary["%s_rules_note" % rule] = "the original re-score did not keep the %s rule per unit; after: %d exact, %d true edges (strict)" % (
            rule, sum(new[k]["rule_" + rule]["strict"].get("exact") or 0 for k in new),
            sum(new[k]["rule_" + rule]["strict"].get("edge_tp") or 0 for k in new))
    doc = {"_t0_warning": new_doc["_t0_warning"], "old": str(OLD.relative_to(ROOT)), "new": str(NEW.relative_to(ROOT)),
           "summary": summary, "unit_changes": rows, "turn_changes": turn_rows,
           "sensitivity_AB_strict": sensitivity(sealed, baseline)}
    (HERE / "unit_changes.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(doc["sensitivity_AB_strict"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
