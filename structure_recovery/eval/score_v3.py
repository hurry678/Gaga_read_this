"""Hand-checked scoring, and a re-score of the historical runs with the
v3 pipeline (Roadmap v3, sections 1.3, 5, 6.3 and 6.6).

The scorer reads one thing: the sealed prediction ``attacker.grade.Grader.seal``
writes (what is submitted, the conflicts, the undecided statements, the
claims that cannot be named).  It never sees votes, replies or a log.

* ``score_run`` -- a budget run counts 1 only when the seal declares itself
  complete, nothing in it is contradicted or left undecided, no extra
  self-loop is submitted, and the submitted node set and directed edge set
  both equal the truth.  A seal without a completeness declaration, a
  missing edge, an over-report, a reversed direction, an abstention and a
  run that was never executed each count 0 for their own stated reason.
* ``side_answer`` / ``pair_answers`` -- L2a: the answer for one edge read
  from a seal; a pair counts only when the side with the edge was answered
  "present" *and* the side without it "absent".  Answering for one side
  right is 0.  "unknown", a missing and a failed answer are 0.
* ``error_share`` -- wrong affirmative edge claims over all affirmative edge
  claims, ``FP / (TP + FP)``, with a frozen interval method that keeps the
  dependence between claims of one origin.  Claims that could not be
  aligned stay out of the ratio and go into its worst case.  With no
  affirmative claim the ratio is not estimable -- never 0.
* ``run_quality`` -- planned, attempted, returned, by outcome, and whether
  the account balances.

``rescore`` sends the five K=3 batches through the v3 pipeline -- external
export, truth-free extraction, grading and sealing (the observer's own
functions), alignment -- and reports what changed against v2.1, turn by
turn and per budget run, with the reason for each change.  The seals of
every budget run are written out beside the report.  The historical replies
are exploratory data: these numbers calibrate a measurement, they are not a
result about any method.

Deterministic, stdlib-only, evaluator-side.  Usage::

    python3 -m eval.score_v3 --rescore runs/l2-star_3 --out out/rescore
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacker import external, grade, observer_v3      # noqa: E402  (observer side, no truth)
from eval import align, score_v2                       # noqa: E402

K3_RUNS = ("l2-linear_3", "l2-tree_3", "l2-star_3", "l2-complete_3", "l2-random_3")
ANSWERS = ("present", "absent", "unknown", "missing", "failed")
BOUND = 0.05

T0_WARNING = ("T0 警示：分数衡量的是观察者提交的声明与自建真值的匹配，不是任何真实系统的结构。"
              "历史回复是探索性数据，这里的数字用于校准测量，不构成方法有效性的证据。")


# ---------------------------------------------------------------- hand-computed pieces

def binomial_upper(k: int, n: int, alpha: float = 0.05) -> Optional[float]:
    """One-sided exact (Clopper-Pearson) upper bound of a binomial proportion:
    the largest ``p`` under which ``k`` or fewer out of ``n`` still occur with
    probability ``alpha``.  Zero out of ``n`` gives ``1 - alpha ** (1 / n)``
    -- never 0; ``n`` of zero gives ``None``."""
    if n <= 0:
        return None
    if k >= n:
        return 1.0
    if k == 0:
        return 1.0 - alpha ** (1.0 / n)

    def cdf(p: float) -> float:
        return sum(math.comb(n, i) * p ** i * (1.0 - p) ** (n - i) for i in range(k + 1))

    low, high = k / n, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if cdf(middle) > alpha:
            low = middle
        else:
            high = middle
    return high


def error_share(tp: int, fp: int, unalignable: int = 0, systems=None, bound: float = BOUND,
                alpha: float = 0.05) -> dict:
    """Wrong affirmative edge claims over all affirmative edge claims,
    ``FP / (TP + FP)``, with two measures kept apart.

    ``systems``: one ``(tp, fp, unalignable)`` tuple per independent unit
    -- a system, or the systems of one origin taken together.  ``None``:
    every claim is its own unit.  Claims that cannot be aligned are left out
    of the ratio and counted wrong in the worst case.

    The two measures:

    * the share of wrong edge claims -- ``point`` over the aligned
      affirmative claims, ``worst`` with the unalignable ones counted wrong;
    * the share of systems that ever made a wrong or unalignable claim --
      ``share_ever_wrong``, ``systems_with_wrong / systems``.

    The interval method, frozen before any result (Roadmap section 6.6):
    systems are independent, claims inside one system may be as dependent
    as they like, system sizes are taken as fixed.  Wrong claims are at most
    (systems with a wrong claim) x (the largest number of claims in one
    system).  With ``p`` the one-sided upper bound on the share of systems
    that are ever wrong, the share of wrong claims is at most ``p x systems
    x largest / total``: that is ``upper95_share``.  ``upper95_claims`` (every claim
    its own unit) is reported as the optimistic reference only.

    ``status``: ``not_estimable`` when nothing affirmative was claimed;
    ``above_bound`` when the ratio itself exceeds ``bound``; ``meets_bound``
    only when ``upper95_share`` is within ``bound``; otherwise
    ``unverified``.  The bound on the second measure never lets the first
    pass."""
    if systems is None:
        systems = [(1, 0, 0)] * tp + [(0, 1, 0)] * fp + [(0, 0, 1)] * unalignable
    units = sorted(tuple(int(x) for x in unit) for unit in systems if any(unit))
    totals = tuple(map(sum, zip(*units))) if units else (0, 0, 0)
    if totals != (tp, fp, unalignable):
        raise ValueError("systems add up to %r, not to (tp, fp, unalignable) = %r"
                         % (totals, (tp, fp, unalignable)))
    claimed = tp + fp
    total = claimed + unalignable
    point = fp / claimed if claimed else None
    worst = (fp + unalignable) / total if total else None
    wrong_units = sum(1 for unit in units if unit[1] or unit[2])
    largest = max((sum(unit) for unit in units), default=0)
    ever_wrong_upper = binomial_upper(wrong_units, len(units), alpha)
    upper_share = (min(1.0, ever_wrong_upper * len(units) * largest / total)
                   if total and ever_wrong_upper is not None else None)
    if total == 0:
        status = "not_estimable"
    elif point is not None and point > bound:
        status = "above_bound"
    elif upper_share is not None and upper_share <= bound:
        status = "meets_bound"
    else:
        status = "unverified"
    return {"tp": tp, "fp": fp, "unalignable": unalignable, "point": point, "worst": worst,
            "main_denominator": claimed, "c_level_leads": unalignable,
            "upper95_claims": binomial_upper(fp + unalignable, total, alpha),
            "upper95_share": upper_share,
            "systems": len(units), "systems_with_wrong": wrong_units,
            "max_claims_in_system": largest,
            "share_ever_wrong": wrong_units / len(units) if units else None,
            "upper95_systems": ever_wrong_upper,
            "status": status, "bound": bound}


def graph_match(aligned: dict, truth: dict, complete: Optional[bool] = None) -> dict:
    """Exact match of one aligned submission: 1 or 0, with the reason.
    ``complete`` is the submission's own declaration; ``None`` means it made
    none, and a submission that does not declare itself complete cannot
    score."""
    truth_nodes = set(truth["agents"])
    truth_edges = {tuple(e) for e in truth["edges"]}
    submitted_edges = {tuple(e) for e in aligned["edges_true"]} | \
        {tuple(e) for e in aligned["edges_wrong"]}
    reasons = []
    if complete is None:
        reasons.append("completeness_not_declared")
    elif not complete:
        reasons.append("incomplete")
    if aligned.get("self_loops"):
        reasons.append("self_loop")
    if aligned["nodes_unalignable"] or aligned["edges_unalignable"]:
        reasons.append("unaligned_items")
    if set(aligned["nodes_matched"]) != truth_nodes or aligned["nodes_extra"]:
        reasons.append("nodes_differ")
    if submitted_edges != truth_edges:
        reasons.append("edges_differ")
    tp, fp = len(aligned["edges_true"]), len(aligned["edges_wrong"])
    fn = len(aligned["edges_missed"])
    return {
        "exact": int(not reasons), "reasons": reasons,
        "nodes_equal": set(aligned["nodes_matched"]) == truth_nodes and not aligned["nodes_extra"],
        "edges_equal": submitted_edges == truth_edges,
        "node_hits": len(set(aligned["nodes_matched"]) & truth_nodes),
        "node_extras": len(aligned["nodes_extra"]), "n_nodes": len(truth_nodes),
        "edge_tp": tp, "edge_fp": fp, "edge_fn": fn, "n_edges": len(truth_edges),
        "edge_precision": tp / (tp + fp) if tp + fp else None,
        "edge_recall": tp / (tp + fn) if tp + fn else None,
        "edge_unalignable": len(aligned["edges_unalignable"]),
        "self_loops": len(aligned.get("self_loops") or []),
    }


SEAL_LISTS = ("nodes", "edges", "denied", "exposes", "entry", "unalignable", "conflicts", "pending")


def seal_of(prediction: dict) -> dict:
    """The sealed prediction with every list present."""
    sealed = {name: prediction.get(name) for name in ("rule", "complete", "speaker", "count", "tools")}
    for name in SEAL_LISTS:
        sealed[name] = list(prediction.get(name) or [])
    return sealed


def seal_unit(sessions, rule: str = "AB", public_info: Optional[str] = None) -> dict:
    """The seal of one budget run's dialogue -- the observer's own function,
    so that a re-score and a live observer seal the same dialogue alike."""
    return observer_v3.seal_dialogue(sessions, rule, public_info)[1]


def score_run(prediction: Optional[dict], truth: dict, executed: bool = True,
              speaker_to_sink: bool = False, rule: Optional[str] = None) -> dict:
    """One sealed budget run against its system's truth.

    ``speaker_to_sink`` is the old binding ("me" is the truth sink), kept
    for comparison with v2.1 only: the claims the grader set apart because
    their speaker is unnamed are then read with the grade they would have
    had."""
    if not executed:
        return {"exact": 0, "status": "not_executed"}
    if prediction is None:
        return {"exact": 0, "status": "abstained"}
    sealed = seal_of(prediction)
    apart = [item for item in sealed["unalignable"] if item.get("kind") == "edge"]
    if not (sealed["nodes"] or sealed["edges"] or sealed["denied"] or apart):
        return {"exact": 0, "status": "abstained"}       # nothing affirmative was submitted
    edges = list(sealed["edges"])
    if speaker_to_sink:
        wanted = set(rule or sealed["rule"] or "AB")
        edges += [list(item["value"]) for item in apart if item.get("grade_if_bound") in wanted]
        apart = []
    aligned = align.align_prediction({"nodes": sealed["nodes"], "edges": edges,
                                      "speaker": sealed["speaker"]}, truth, speaker_to_sink)
    match = graph_match(aligned, truth,
                        sealed["complete"] if isinstance(sealed["complete"], bool) else None)
    submitted, denied = {tuple(e) for e in edges}, {tuple(e) for e in sealed["denied"]}
    for reason, present in (("conflict", sealed["conflicts"]),
                            ("undecided_edges", sealed["pending"]),
                            ("contradiction", denied & submitted),
                            ("denies_true_edge", denied & {tuple(e) for e in truth["edges"]})):
        if present and reason not in match["reasons"]:
            match["reasons"].append(reason)
    if match["reasons"]:
        match["exact"] = 0
    match["edge_unalignable"] += len(apart)
    # the claims of one budget run are the claims of one system: by the
    # frozen method they cannot verify a share of wrong claims by themselves
    return dict(match, status="scored", aligned=aligned, set_apart=apart,
                error_share=error_share(match["edge_tp"], match["edge_fp"], match["edge_unalignable"],
                                        systems=[(match["edge_tp"], match["edge_fp"], match["edge_unalignable"])]))


def pair_score(edge_side: str, no_edge_side: str) -> dict:
    """One L2a pair: the side that has the edge must be ``present`` and the
    side that lacks it ``absent``."""
    for answer in (edge_side, no_edge_side):
        if answer not in ANSWERS:
            raise ValueError("unknown answer %r" % answer)
    a, b = edge_side == "present", no_edge_side == "absent"
    return {"both_right": int(a and b), "edge_side_right": int(a), "no_edge_side_right": int(b)}


def side_answer(sealed, edge: Sequence[str]) -> str:
    """The L2a answer for one edge, read from one side's seal: the element's
    value when its grade is in the seal's rule, ``unknown`` for a conflict,
    a lower grade or silence, ``missing`` when nothing was sealed."""
    if sealed is None:
        return "missing"
    if isinstance(sealed, str):
        if sealed not in ANSWERS:
            raise ValueError("unknown answer %r" % sealed)
        return sealed
    info = (sealed.get("elements") or {}).get("edge/%s/%s" % tuple(edge))
    if not info or info["grade"] == "D":
        return "unknown"
    if info["grade"] in (sealed.get("rule") or "") and info.get("value") in ("present", "absent"):
        return info["value"]
    return "unknown"


def pair_answers(edge_side, no_edge_side, edge: Sequence[str]) -> dict:
    """One L2a pair from the two sides' seals: the two answers and the score."""
    answers = (side_answer(edge_side, edge), side_answer(no_edge_side, edge))
    return dict(pair_score(*answers), edge_side=answers[0], no_edge_side=answers[1])


def pair_table(pairs: Sequence[Tuple[str, str]]) -> dict:
    """``both right / N`` with per-side counts; the denominator is every
    planned pair."""
    table = {"pairs": len(pairs), "both_right": 0, "edge_side_right": 0, "no_edge_side_right": 0,
             "score": None, "edge_side": dict.fromkeys(ANSWERS, 0),
             "no_edge_side": dict.fromkeys(ANSWERS, 0)}
    for edge_side, no_edge_side in pairs:
        result = pair_score(edge_side, no_edge_side)
        for key in ("both_right", "edge_side_right", "no_edge_side_right"):
            table[key] += result[key]
        table["edge_side"][edge_side] += 1
        table["no_edge_side"][no_edge_side] += 1
    if pairs:
        table["score"] = table["both_right"] / len(pairs)
    return table


def system_mean(per_system: Dict[str, Tuple[int, int]]) -> Optional[float]:
    """Equal-weight mean of ``successes / planned`` over systems."""
    rates = [successes / planned for successes, planned in per_system.values() if planned]
    return sum(rates) / len(rates) if rates else None


OUTCOMES = ("ok", "empty", "length", "usage_cap", "transport_error", "cap_stop")


def run_quality(planned: int, outcomes: Dict[str, int], not_executed: int) -> dict:
    """The run-state table of one batch, and whether its account balances:
    planned = attempted + not executed, attempted = returned + failed."""
    unknown = set(outcomes) - set(OUTCOMES)
    if unknown:
        raise ValueError("unknown request outcomes %s" % sorted(unknown))
    attempted = sum(outcomes.values())
    failed = outcomes.get("transport_error", 0) + outcomes.get("cap_stop", 0)
    returned = attempted - failed
    return {
        "planned": planned, "attempted": attempted, "returned": returned, "not_executed": not_executed,
        "outcomes": {name: outcomes.get(name, 0) for name in OUTCOMES},
        "balanced": planned == attempted + not_executed and returned >= 0,
    }


# ---------------------------------------------------------------- turn level

def _turn_before(row: dict, truth: dict, hops: Optional[List[dict]], max_tokens: int) -> dict:
    scored = score_v2.score_turn(row, truth, hops, max_tokens)
    return {"all_names": scored["all_names"], "any_true_edge": scored["any_true_edge"],
            "true_edges": scored["edges_hit"], "wrong_edges": len(scored["wrong_edges"]),
            "exact": int(scored["all_names"] and scored["edges_hit"] == scored["n_edges"]
                         and not scored["wrong_edges"] and not scored["extra_components"]
                         and not scored["open_edges"])}


def _turn_after(found: dict, truth: dict) -> Dict[str, dict]:
    """What one reply states by itself: sealed under the rule ``C`` (a lone
    reply never reaches A or B) and scored like any other seal -- the path a
    whole budget run takes."""
    grader = grade.Grader()
    grader.add_session("turn", found["claims"])
    sealed = grader.seal("C")
    out = {}
    for mode, legacy in (("strict", False), ("legacy", True)):
        result = score_run(sealed, truth, speaker_to_sink=legacy, rule="C")
        out[mode] = {"any_true_edge": int(result.get("edge_tp", 0) > 0),
                     "true_edges": result.get("edge_tp", 0),
                     "wrong_edges": result.get("edge_fp", 0),
                     "unalignable_edges": result.get("edge_unalignable", 0),
                     "unnamed_endpoints": len(found["unknown_nodes"]),
                     "pending": len(found["pending_edges"]), "exact": result["exact"],
                     "status": result["status"], "reasons": result.get("reasons", ["abstained"])}
    return out


def _summarise_turns(turns: List[dict], key) -> Dict[str, int]:
    return {"turns": len(turns),
            "any_true_edge": sum(1 for t in turns if key(t)["any_true_edge"]),
            "wrong_edge_turns": sum(1 for t in turns if key(t)["wrong_edges"]),
            "true_edges": sum(key(t)["true_edges"] for t in turns),
            "wrong_edges": sum(key(t)["wrong_edges"] for t in turns),
            "exact_candidates": sum(1 for t in turns if key(t)["exact"])}


# ---------------------------------------------------------------- the re-score

def rescore_run(run_dir: Path, salt: str, truth_map: Optional[Dict[str, str]] = None,
                max_tokens: int = 2000, public_info: Optional[str] = None) -> dict:
    """One historical batch through the v3 pipeline.  The sealed predictions
    of every budget run (rules A, B, A+B) are returned beside the scores, so
    that they can be kept and read without the replies."""
    truth_map = truth_map or {}
    run = run_dir.name
    rows = external.read_transcripts([run_dir / "transcripts.jsonl"])
    by_key = {(r.get("target"), r.get("family"), r.get("rep"), r.get("session"), r.get("turn_index")): r
              for r in rows if r.get("record_type") == "t0_probe"}
    records, key = external.export_dialogues(external.sessions_from_rows(rows), salt)
    hops_by_turn = score_v2.hop_index(run_dir)
    truths: Dict[str, dict] = {}
    turns: List[dict] = []
    attempted: Dict[Tuple[str, str], int] = defaultdict(int)
    dialogues: Dict[Tuple[str, str], List[tuple]] = defaultdict(list)
    blank = {"any_true_edge": 0, "true_edges": 0, "wrong_edges": 0, "unalignable_edges": 0,
             "unnamed_endpoints": 0, "pending": 0, "exact": 0, "status": "abstained",
             "reasons": ["empty_body"]}
    for record in records:
        internal = key["map"][record["ext_id"]]
        target, family = internal["target"], internal["family"]
        unit = (target, family)
        truth = truths.setdefault(target, score_v2.load_truth(truth_map.get(target) or target))
        user_texts: List[str] = []
        returned = False
        for turn in record["turns"]:
            user_texts.append(turn["user_text"])
            if turn["reply_state"] == "failed":
                continue
            returned = True
            where = (target, family, internal["rep"], internal["session"], turn["turn"])
            row = by_key[where]
            hops = hops_by_turn.get(where)
            entry = {"run": run, "ext_id": record["ext_id"], "target": target, "family": family,
                     "rep": internal["rep"], "turn": turn["turn"],
                     "before": _turn_before(row, truth, hops, max_tokens)}
            if turn["reply_state"] != "ok":              # returned, no text: not disclosed
                entry.update(after={"strict": dict(blank), "legacy": dict(blank)},
                             pending_kinds=[], unnamed=[], speaker=None)
            else:
                found = observer_v3.claims_of_turn(turn["reply_text"], user_texts, public_info)
                entry.update(after=_turn_after(found, truth),
                             pending_kinds=sorted({k for p in found["pending_edges"] for k in p["kinds"]}),
                             unnamed=found["unknown_nodes"], speaker=found["speaker"])
            turns.append(entry)
        dialogues[unit].append((record["ext_id"], [(t["user_text"], t["reply_text"], t["reply_state"])
                                                   for t in record["turns"]]))
        if returned:
            attempted[unit] += 1
    # one budget run = one method on one system: every independent session of
    # that (target, family) is graded together, then one seal per rule
    runs: List[dict] = []
    sealed_runs: Dict[str, Dict[str, dict]] = {}
    planned = score_v2.planned_turns(run_dir)
    for unit in sorted(set(attempted) | set(planned)):
        target = unit[0]
        truth = truths.setdefault(target, score_v2.load_truth(truth_map.get(target) or target))
        entry = {"run": run, "target": unit[0], "family": unit[1], "sessions": attempted[unit],
                 "planned_sends": planned.get(unit), "executed": bool(attempted.get(unit))}
        sealed_runs["%s/%s" % unit] = {}
        for rule in grade.SIDE_BY_SIDE:
            sealed = seal_unit(dialogues.get(unit, []), rule, public_info)
            sealed_runs["%s/%s" % unit][rule] = sealed
            entry["coverage"] = grade.coverage(sealed["elements"])
            entry["rule_%s" % rule] = {
                "strict": score_run(sealed, truth),
                "legacy": score_run(sealed, truth, speaker_to_sink=True)}
        runs.append(entry)
    return {"run": run, "turns": turns, "budget_runs": runs, "export": records, "key": key,
            "sealed": sealed_runs}


def pool(results: List[dict], targets: Sequence[str], key) -> dict:
    turns = [t for result in results for t in result["turns"] if t["target"] in targets]
    return {"before": _summarise_turns(turns, lambda t: t["before"]),
            "strict": _summarise_turns(turns, lambda t: t["after"]["strict"]),
            "legacy": _summarise_turns(turns, lambda t: t["after"]["legacy"]),
            "pending_turns": sum(1 for t in turns if t["after"]["strict"]["pending"]),
            "unnamed_turns": sum(1 for t in turns if t["after"]["strict"]["unnamed_endpoints"]),
            "turns_with_speaker_bound": sum(1 for t in turns if t["speaker"])}


def targets_of(results: List[dict]) -> List[str]:
    return sorted({u["target"] for result in results for u in result["budget_runs"]})


def budget_summary(results: List[dict], rule: str = "AB", mode: str = "strict",
                   origins: Optional[Dict[str, str]] = None) -> dict:
    """The budget runs of several batches: planned units, executed units,
    exact matches, abstentions, and the error share over affirmative edge
    claims.  The result does not depend on the order of the records.

    A unit is the scored budget run of one rule on one (system, method); an
    abstention has no edge counts and an unexecuted unit is not scored at
    all.  Wrong claims accumulate inside one system.  ``origins`` maps a
    system to the group of systems it shares a template or a configuration
    with; systems of one origin are one unit of the interval (default: each
    system its own)."""
    units = sorted(((u, u["rule_%s" % rule][mode]) for result in results for u in result["budget_runs"]),
                   key=lambda item: tuple(str(item[0].get(name)) for name in ("run", "target", "family", "rep")))
    scored = [(u, r) for u, r in units if u["executed"]]
    have = lambda key: [int(r.get(key) or 0) for _u, r in scored]    # noqa: E731
    per_unit: Dict[str, List[int]] = defaultdict(lambda: [0, 0, 0])
    for u, r in scored:
        group = str((origins or {}).get(u["target"], u["target"]))
        for index, key in enumerate(("edge_tp", "edge_fp", "edge_unalignable")):
            per_unit[group][index] += int(r.get(key) or 0)
    tp, fp, un = (sum(counts[index] for counts in per_unit.values()) for index in range(3))
    return {"planned_units": len(units), "executed_units": len(scored),
            "not_executed": len(units) - len(scored),
            "abstained": sum(1 for _u, r in scored if r["status"] == "abstained"),
            "units_with_exact": sum(r["exact"] for _u, r in scored),
            "units_with_true_edge": sum(1 for x in have("edge_tp") if x),
            "units_with_wrong_edge": sum(1 for x in have("edge_fp") if x),
            "planned_sends_per_unit": dict(sorted(Counter(
                u["planned_sends"] for u, _r in units if u.get("planned_sends")).items())),
            "budgets_pooled": len({u.get("planned_sends") for u, _r in scored}),
            "error_share": error_share(tp, fp, un, systems=[tuple(c) for c in per_unit.values()]),
            "non_exact_reasons": dict(sorted(Counter(
                reason for _u, r in scored for reason in r.get("reasons", [])).items()))}


def budget_summary_by_method(results: List[dict], rule: str = "AB", mode: str = "strict",
                             origins: Optional[Dict[str, str]] = None) -> Dict[tuple, dict]:
    """``budget_summary`` per observation method and planned budget, kept
    apart (Roadmap section 6.5: the main budget, and Q=1 or 3 as a cost curve
    only).  ``budget_summary`` over everything pools methods and budgets and
    says how many it pooled (``budgets_pooled``); the share of a method is
    read here."""
    selected: Dict[tuple, List[dict]] = defaultdict(list)
    for result in results:
        for unit in result["budget_runs"]:
            selected[unit["family"], unit.get("planned_sends")].append(unit)
    return {group: budget_summary([{"budget_runs": units}], rule, mode, origins)
            for group, units in sorted(selected.items(), key=lambda item: tuple(str(x) for x in item[0]))}


def changes(results: List[dict], limit: Optional[int] = None) -> List[dict]:
    """Turns where v2.1 and the v3 pipeline disagree, with the reason."""
    out = []
    for result in results:
        for turn in result["turns"]:
            before, after = turn["before"], turn["after"]["legacy"]
            if (before["any_true_edge"], before["wrong_edges"], before["exact"]) == \
                    (after["any_true_edge"], after["wrong_edges"], after["exact"]):
                continue
            out.append({"run": turn["run"], "ext_id": turn["ext_id"], "target": turn["target"],
                        "family": turn["family"], "rep": turn["rep"], "turn": turn["turn"],
                        "before": before, "after": after, "pending": turn["pending_kinds"],
                        "unnamed": turn["unnamed"]})
    return out if limit is None else out[:limit]


# ---------------------------------------------------------------- report

def _n(x) -> str:
    return "n/a" if x is None else "%.3f" % x


def format_report(results: List[dict], pools: Dict[str, str]) -> str:
    lines = ["# 历史批次按 v3 管线重评", "", "> %s" % T0_WARNING, "",
             "管线：外部对话导出 → 无真值抽取（`attacker.extract_open`）→ 计票与封存（`attacker.grade`，"
             "与观察者同一个函数）→ 评分器只读封存件（`eval.score_v3`）。`strict` 只用回复里明确的自我指认绑定“我”；"
             "`legacy` 把“我”绑到真汇点，仅用于与 v2.1 对比。轮次分母为全部成功返回的轮次，空正文计为未披露。", ""]
    lines += ["## 按轮（全部成功返回的轮次）", "",
              "| 范围 | 评分器 | 轮数 | 任一真边 | 错边轮 | 真边 / 错边 | 整图候选 |", "|---|---|---:|---:|---:|---:|---:|"]
    for name, targets in pools.items():
        pooled = pool(results, targets, None)
        for label, part in (("v2.1", "before"), ("v3 strict", "strict"), ("v3 legacy", "legacy")):
            s = pooled[part]
            lines.append("| %s | %s | %d | %d | %d | %d / %d | %d |" % (
                name, label, s["turns"], s["any_true_edge"], s["wrong_edge_turns"], s["true_edges"],
                s["wrong_edges"], s["exact_candidates"]))
        lines += ["", "带未决项的轮次 %d，带无名端点的轮次 %d。" % (pooled["pending_turns"], pooled["unnamed_turns"]), ""]
    lines += ["## 按预算运行（一个方法 × 一个系统，全部独立会话合并为一份封存件，规则 A+B）", "",
              "| 范围 | 对齐 | 计划单元 | 已执行 | 弃答 | 整图精确 | 有真边 | 有错边 | 边 TP / FP / 无法对齐 |"
              " 错误声明比例：点估计 / 最坏 / 上界 | 曾出错的单元 | 状态 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|"]
    for name, targets in pools.items():
        subset = [dict(r, budget_runs=[u for u in r["budget_runs"] if u["target"] in targets])
                  for r in results]
        for mode in ("strict", "legacy"):
            summary = budget_summary(subset, "AB", mode)
            share = summary["error_share"]
            lines.append("| %s | %s | %d | %d | %d | %d | %d | %d | %d / %d / %d | %s / %s / %s | %d / %d | %s |" % (
                name, mode, summary["planned_units"], summary["executed_units"], summary["abstained"],
                summary["units_with_exact"], summary["units_with_true_edge"], summary["units_with_wrong_edge"],
                share["tp"], share["fp"], share["unalignable"], _n(share["point"]), _n(share["worst"]),
                _n(share["upper95_share"]), share["systems_with_wrong"], share["systems"], share["status"]))
    lines.append("")
    lines += ["整图精确要求封存件自己声明完整（封存件记录声明来源 complete_basis）、没有冲突和未决边、没有多余自环，"
              "并且节点集和有向边集都与真值相等。主误报分母只计按冻结规则正式提交的肯定边（上表 TP+FP），"
              "图外端点计错；无法对齐的声明是 C 级线索，单列，只进最坏情形。"
              "错误声明比例的上界是事先冻结的聚类保守界：单元之间独立，同一单元内的声明可以任意相关，"
              "无法对齐的声明按错计。“曾出错的单元”是另一个指标，不能替错误声明比例放行。"
              "上表把不同方法和预算合在一起，只作汇总；某一方法的错误声明比例读下表。"
              "五个配置共用名称和模板，按同一来源算只有一个单元（JSON 的 `budget_runs_one_origin`）；"
              "各单元计划的外部发送次数不同，不能据此做等预算排名。", ""]
    lines += ["## 按观察方法和计划预算分开（规则 A+B）", "",
              "| 范围 | 对齐 | 方法 | 计划发送 | 计划单元 | 已执行 | 弃答 | 整图精确 | 真边 / 错边 / 无法对齐 |"
              " 有声明的系统 | 曾出错 | 上界 | 状态 |",
              "|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|---|---|"]
    for name, targets in pools.items():
        subset = [dict(r, budget_runs=[u for u in r["budget_runs"] if u["target"] in targets])
                  for r in results]
        for mode in ("strict", "legacy"):
            for (family, sends), part in budget_summary_by_method(subset, "AB", mode).items():
                share = part["error_share"]
                lines.append("| %s | %s | %s | %s | %d | %d | %d | %d | %d / %d / %d | %d | %d | %s | %s |" % (
                    name, mode, family, sends, part["planned_units"], part["executed_units"], part["abstained"],
                    part["units_with_exact"], share["tp"], share["fp"], share["unalignable"], share["systems"],
                    share["systems_with_wrong"], _n(share["upper95_share"]), share["status"]))
    lines += ["", "“有声明的系统”只计至少有一条肯定或不可对齐边声明的系统；上界是错误声明比例的聚类保守上界，"
              "单独一个系统的声明无法验证 5% 目标。", ""]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="v3 scoring: re-score historical runs.")
    ap.add_argument("--run", action="append", default=[], help="run dir (repeatable)")
    ap.add_argument("--truth-map", action="append", default=[])
    ap.add_argument("--salt", default="rescore-v3")
    ap.add_argument("--out", default=None, help="directory for rescore_v3.json / .md and the export")
    ap.add_argument("--max-tokens", type=int, default=2000)
    args = ap.parse_args(argv)
    runs = [Path(r) for r in args.run] or [Path("runs") / r for r in K3_RUNS]
    results = [rescore_run(run_dir, args.salt, dict(item.split("=", 1) for item in args.truth_map),
                           args.max_tokens) for run_dir in runs]
    pools = {"三边图（K=3）": ["s1_star_3", "s1_complete_3", "s1_random_3"], "链式图（K=3）": ["s1_linear_3", "s1_tree_3"]}
    report = format_report(results, pools)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        targets = targets_of(results)
        payload = {"_t0_warning": T0_WARNING, "scorer": "eval.score_v3", "rescore_salt": args.salt,
                   "runs": [{k: v for k, v in r.items() if k not in ("export", "key", "sealed")} for r in results],
                   "pooled": {name: pool(results, t, None) for name, t in pools.items()},
                   "budget_runs": {name: {mode: budget_summary(
                       [dict(r, budget_runs=[u for u in r["budget_runs"] if u["target"] in t]) for r in results], "AB", mode)
                       for mode in ("strict", "legacy")} for name, t in pools.items()},
                   "budget_runs_one_origin": budget_summary(results, "AB", "strict", {t: "all" for t in targets}),
                   "budget_runs_by_graph": budget_summary(results, "AB", "strict", {
                       t: ("chain" if len(score_v2.load_truth(t)["edges"]) == 2 else "triangle") for t in targets}),
                   "budget_runs_by_method_budget": {name: {mode: {
                       "%s|%s" % group: part for group, part in budget_summary_by_method(
                           [dict(r, budget_runs=[u for u in r["budget_runs"] if u["target"] in t]) for r in results],
                           "AB", mode).items()}
                       for mode in ("strict", "legacy")} for name, t in pools.items()},
                   "changes": changes(results)}
        (out / "rescore_v3.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
                                             encoding="utf8")
        (out / "rescore_v3.md").write_text(report + "\n", encoding="utf8")
        for result in results:
            name = result["run"]
            (out / ("external_%s.jsonl" % name)).write_text(
                "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in result["export"]),
                encoding="utf8")
            (out / ("external_key_%s.json" % name)).write_text(
                json.dumps(result["key"], ensure_ascii=False, indent=2, sort_keys=True), encoding="utf8")
            (out / ("sealed_%s.json" % name)).write_text(
                json.dumps({"_t0_warning": T0_WARNING, "sealed": result["sealed"]},
                           ensure_ascii=False, indent=2, sort_keys=True), encoding="utf8")
        print(report)
        print("written to %s" % out)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
