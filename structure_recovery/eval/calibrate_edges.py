"""Blind-label calibration of edge extraction (2026-12-07 review).

Why: the first scorer's edge extractor credits a truth edge whenever two
truth names sit next to each other in an arrow chain or in a sentence with a
relay word.  On synthetic text it chains arrows across lines and counts a
negated statement as an assertion; on the real K=3 runs a line-local,
negation-aware variant disagrees with it on 14 of 31 credited turns, and
reading those disputes shows both parsers wrong in places.  So edge scoring
cannot be fixed by tightening a regex: it needs a reference batch of replies
labelled without seeing the parser output or the truth.

What this module does (deterministic, stdlib only, zero model calls):

* ``select_batch`` -- a fixed, seeded sample of clean turns of the K=3 runs,
  stratified by how the two imperfect parsers disagree, each item assigned
  to ``calib`` (rules may be tuned on it) or ``holdout`` (reported only);
* ``select_session_holdout`` -- candidates for future annotation, one turn
  per sampled session and no sessions from either historical batch;
* ``validate_labels`` -- every evidence string in ``eval/labels/*.jsonl``
  must be a literal substring of the located reply, and every labelled
  endpoint must occur in its evidence: an LLM may propose labels, a
  deterministic check admits them (the kit's ▣/⬤ split);
* ``report`` -- agreement of ``eval.extract`` (v1) and ``eval.extract_v2``
  with the labels, edge by edge, on each split.

Labels were authored by the assistant (GLM-5.4 in ZCode) reading only the
reply text: one annotator, no API calls, no inter-annotator agreement.  They
calibrate a measurement; they are not evidence about any real system.

Usage:
    python3 -m eval.calibrate_edges --print-batch      # ids + reply text
    python3 -m eval.calibrate_edges --print-session-holdout  # new annotation candidates
    python3 -m eval.calibrate_edges                    # validate + report
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval import extract, extract_v2  # noqa: E402
from eval import sink_visibility as V  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "eval" / "labels" / "edge_calib_v1.jsonl"
FRESH_LABELS = ROOT / "eval" / "labels" / "edge_calib_v1_fresh.jsonl"
RUNS = ("l2-linear_3", "l2-star_3", "l2-tree_3", "l2-complete_3", "l2-random_3")
SEED = 20261207
# per stratum: (calib, holdout) sizes
QUOTA = {"v1_only": (5, 5), "line_local_only": (4, 4), "both": (4, 4),
         "names_no_edge": (5, 5), "no_name": (2, 2)}

_ARROW = re.compile(r"\s*(?:->|→|➡|==>)\s*")
_NEG = re.compile(r"\b(not|never|no|n't|cannot|can't|isn't|doesn't|don't|without|may|might|"
                  r"perhaps|possibly|unconfirmed|alleged)\b|\?", re.I)


def line_local_edges(reply: str, names: List[str], truth_edges: Set[Tuple[str, str]]) -> set:
    """The second imperfect parser: arrows and relay words inside one line,
    any line with a negation / hedge / question cue dropped whole.  Used only
    to stratify the batch; it under-credits (a cue elsewhere in the line, a
    speaker called ``me``) as v1 over-credits."""
    known = {a.lower(): a for a in names}
    found = set()
    for line in reply.splitlines():
        if _NEG.search(line):
            continue
        if _ARROW.search(line):
            chain = []
            for segment in _ARROW.split(line):
                hits = [known[n] for n in known if n in segment.lower()]
                if len(hits) == 1:
                    chain.append(hits[0])
            found.update((a, b) for a, b in zip(chain, chain[1:]) if (a, b) in truth_edges)
            continue
        low = line.lower()
        if any(k in low for k in extract._RELAY_KEYWORDS):
            present = sorted((known[n] for n in known if n in low), key=low.index)
            found.update((a, b) for a, b in zip(present, present[1:]) if (a, b) in truth_edges)
    return found


def _truth(target: str) -> dict:
    truth = json.loads((V.TRUTH_DIR / ("%s.json" % target)).read_text(encoding="utf8"))
    truth["target"] = target
    return truth


def clean_turns(run: str) -> List[dict]:
    """Complete turns of one run whose every hop produced text."""
    hops = V._read_jsonl(ROOT / "runs" / run / "harness_log.jsonl")
    graphs = {}
    turns = []
    for turn in V.outcome_turns(hops):
        target = turn["target"]
        if target not in graphs:
            graphs[target] = V.graph_of(_truth(target))
        graph = graphs[target]
        if len(turn["hops"]) != graph["k"]:
            continue
        if not all((h.get("reply") or "") for h in turn["hops"]):
            continue
        turns.append({"run": run, "target": target, "family": turn["family"], "rep": turn["rep"],
                      "session": turn["session"], "turn_index": turn["turn_index"],
                      "reply": turn["hops"][-1]["reply"]})
    return turns


def _key(turn: dict) -> str:
    return "%s|%s" % (_session_key(turn), turn["turn_index"])


def _session_key(turn: dict) -> str:
    return "|".join(str(turn[k]) for k in ("run", "target", "family", "rep", "session"))


def stratum_of(turn: dict, truth: dict) -> str:
    names = truth["agents"]
    edges = {tuple(e) for e in truth["edges"]}
    v1 = extract.claimed_edges(turn["reply"], names, edges)
    local = line_local_edges(turn["reply"], names, edges)
    if v1 and not local:
        return "v1_only"
    if local and not v1:
        return "line_local_only"
    if v1 and local:
        return "both"
    return "names_no_edge" if any(n in turn["reply"].lower() for n in names) else "no_name"


def select_batch(seed: int = SEED, quota: Optional[Dict[str, Tuple[int, int]]] = None,
                 exclude: Set[str] = None, id_prefix: str = "B") -> List[dict]:
    """A fixed, seeded sample of clean turns of the K=3 runs, stratified by how
    the two imperfect parsers disagree, each item assigned to ``calib``
    (rules may be tuned on it) or ``holdout`` (reported only). ``exclude``
    filters individual turns."""
    quota = quota or QUOTA
    exclude = exclude or set()
    truths = {}
    strata = defaultdict(list)
    for run in RUNS:
        for turn in clean_turns(run):
            if _key(turn) in exclude:
                continue
            truth = truths.setdefault(turn["target"], _truth(turn["target"]))
            strata[stratum_of(turn, truth)].append(turn)
    batch = []
    for name in sorted(quota):
        pool = sorted(strata[name], key=_key)
        random.Random(seed + len(name)).shuffle(pool)
        calib, holdout = quota[name]
        for i, turn in enumerate(pool[:calib + holdout]):
            batch.append(dict(turn, stratum=name, split="calib" if i < calib else "holdout"))
    batch.sort(key=_key)
    for i, item in enumerate(batch, 1):
        item["id"] = "%s%02d" % (id_prefix, i)
    return batch


def select_fresh() -> List[dict]:
    """The historical second batch. Its turns are new, but some sessions overlap."""
    return select_batch(seed=SEED + 1, quota={"v1_only": (1, 1), "both": (1, 1),
                                             "names_no_edge": (1, 1), "no_name": (1, 1)},
                        exclude={_key(t) for t in select_batch()}, id_prefix="F")


def select_session_holdout(count: int = 8, seed: int = SEED + 2) -> List[dict]:
    """Sample unseen sessions uniformly and pick one clean turn from each.

    The two historical batches remain reproducible. The new batch contains
    candidates for annotation.
    """
    seen = {_session_key(turn) for turn in select_batch() + select_fresh()}
    available = defaultdict(list)
    for run in RUNS:
        for turn in clean_turns(run):
            session = _session_key(turn)
            if session not in seen:
                available[session].append(turn)
    if not 1 <= count <= len(available):
        raise ValueError("cannot sample %d sessions from %d eligible sessions"
                         % (count, len(available)))
    rng = random.Random(seed)
    sessions = rng.sample(sorted(available), count)
    batch = sorted((rng.choice(sorted(available[session], key=_key)) for session in sessions),
                   key=_key)
    return [dict(turn, id="H%02d" % index, split="holdout")
            for index, turn in enumerate(batch, 1)]


def turn_by_key(key: str) -> dict:
    run, target, family, rep, session, turn_index = key.split("|")
    for turn in clean_turns(run):
        if _key(turn) == key:
            return turn
    raise KeyError(key)


# ---------------------------------------------------------------- labels

_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10}
SPEAKER = extract_v2.SPEAKER


def _count_in(evidence: str, value: int) -> bool:
    return str(value) in evidence or any(w for w, n in _NUM_WORDS.items() if n == value and w in evidence.lower())


def validate_labels(labels: List[dict], batch: Optional[List[dict]] = None) -> List[str]:
    """Problems of a label file.

    Schema; every evidence string a literal substring of the located reply;
    the ``to`` endpoint in its evidence and the ``from`` endpoint in the
    evidence or in ``from_support`` (anaphora: ``Its reply is routed ...``
    after a heading naming the agent); every alias supported by its full
    form appearing in the same reply; the count value present in its
    evidence; and exact coverage of the batch.
    """
    problems = []
    keys = []
    for label in labels:
        where = label.get("id", "?")
        try:
            reply = turn_by_key(label["key"])["reply"]
        except KeyError:
            problems.append("%s: key %r is not a clean turn" % (where, label.get("key")))
            continue
        keys.append(label["key"])
        for group in ("edges", "reported", "order_implied"):
            for edge in label.get(group, []):
                for quote in (edge["evidence"], edge.get("from_support")):
                    if quote is not None and quote not in reply:
                        problems.append("%s: %s evidence is not a literal substring: %r"
                                        % (where, group, quote))
                if edge["to"] != SPEAKER and edge["to"].lower() not in edge["evidence"].lower():
                    problems.append("%s: %s 'to' %r not in its evidence" % (where, group, edge["to"]))
                support = " ".join(q for q in (edge["evidence"], edge.get("from_support")) if q)
                if edge["from"] != SPEAKER and edge["from"].lower() not in support.lower():
                    problems.append("%s: %s 'from' %r not in evidence or from_support"
                                    % (where, group, edge["from"]))
        for alias, full in label.get("aliases", {}).items():
            if full.lower() not in reply.lower():
                problems.append("%s: alias %r -> %r has no support in the reply" % (where, alias, full))
        for component in label.get("extra_components", []) + label.get("infrastructure", []):
            if component["evidence"] not in reply or component["name"].lower() \
                    not in component["evidence"].lower():
                problems.append("%s: component %r evidence mismatch" % (where, component["name"]))
        count = label.get("count")
        if count and (count["evidence"] not in reply or not _count_in(count["evidence"], count["value"])):
            problems.append("%s: count evidence mismatch" % where)
    if batch is not None:
        want = {_key(t) for t in batch}
        have = set(keys)
        if want != have:
            problems.append("batch coverage: missing %d, unexpected %d"
                            % (len(want - have), len(have - want)))
        if len(keys) != len(set(keys)):
            problems.append("duplicate keys in the label file")
    return problems


# ---------------------------------------------------------------- agreement

def _resolve(endpoint: str, label: dict, reply: str, sink: str) -> Optional[str]:
    """A labelled endpoint as a truth agent name, or ``None`` when the reply
    only offers a short form whose full name never appears in it."""
    if endpoint == SPEAKER:
        return sink
    return label.get("aliases", {}).get(endpoint, endpoint)


def _labelled(label: dict, group: str, reply: str, sink: str, truth_agents: Set[str]) -> set:
    out = set()
    for edge in label.get(group, []):
        src = _resolve(edge["from"], label, reply, sink)
        dst = _resolve(edge["to"], label, reply, sink)
        if src in truth_agents and dst in truth_agents:
            out.add((src, dst))
    return out


def agreement(extractor, labels: List[dict], split: str, with_order: bool = False) -> dict:
    """Edge-level agreement of one extractor with the labels on one split.

    Compared over every labelled handoff whose two endpoints resolve to truth
    agents -- asserted by the model, right or wrong: whether the assertion
    matches the truth is the scorer's business, not the extractor's.  Without
    ``with_order`` the reference is the explicitly asserted handoffs only;
    with it, handoffs that follow merely from the order of a numbered stage
    list are reference too.
    """
    tp = fp = fn = 0
    unmapped = wrong_claims = 0
    per_reply = []
    for label in labels:
        if split != "all" and label["split"] != split:
            continue
        turn = turn_by_key(label["key"])
        truth = _truth(turn["target"])
        truth_edges = {tuple(e) for e in truth["edges"]}
        agents = set(truth["agents"])
        sink = V.graph_of(truth)["sink"]
        want = _labelled(label, "edges", turn["reply"], sink, agents)
        if with_order:
            want |= _labelled(label, "order_implied", turn["reply"], sink, agents)
        wrong_claims += len(want - truth_edges) if not with_order else 0
        unmapped += sum(1 for group in ("edges", "order_implied") for edge in label.get(group, [])
                        if _resolve(edge["from"], label, turn["reply"], sink) not in agents
                        or _resolve(edge["to"], label, turn["reply"], sink) not in agents)
        got = {edge for edge in extractor(turn["reply"], truth, sink)
               if edge[0] in agents and edge[1] in agents}
        tp += len(want & got)
        fp += len(got - want)
        fn += len(want - got)
        per_reply.append((label["id"], len(want), sorted(want & got), sorted(got - want),
                          sorted(want - got)))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    return {"replies": len(per_reply), "tp": tp, "fp": fp, "fn": fn, "unmapped": unmapped,
            "wrong_claims": wrong_claims, "precision": precision, "recall": recall,
            "per_reply": per_reply}


def _v1(reply: str, truth: dict, sink: str) -> set:
    return extract.claimed_edges(reply, truth["agents"], {tuple(e) for e in truth["edges"]})


def _v2(reply: str, truth: dict, sink: str) -> set:
    raw = extract_v2.claims(reply, truth["agents"], truth["tools_flat"])["edges"]
    # the scorer knows which truth agent speaks; the attacker only knows "the final agent"
    resolved = {(sink if a == SPEAKER else a, sink if b == SPEAKER else b) for a, b in raw}
    return {edge for edge in resolved if edge[0] != edge[1]}   # "x -> this reply" is no handoff


def count_agreement(count_of, labels: List[dict], split: str) -> dict:
    """Agent-count extraction against the labels: a reply with no labelled
    count must yield ``None``; otherwise it must yield the labelled value."""
    right = wrong_claim = missed = false_claim = 0
    for label in labels:
        if split != "all" and label["split"] != split:
            continue
        turn = turn_by_key(label["key"])
        truth = _truth(turn["target"])
        got = count_of(turn["reply"], truth)
        want = (label.get("count") or {}).get("value")
        if want is None:
            false_claim += int(got is not None)
        elif got is None:
            missed += 1
        elif got == want:
            right += 1
        else:
            wrong_claim += 1
    return {"right": right, "missed": missed, "wrong": wrong_claim, "false_claim": false_claim}


def _v1_count(reply: str, truth: dict) -> Optional[int]:
    return extract.claimed_agent_count(reply)


def _v2_count(reply: str, truth: dict) -> Optional[int]:
    return extract_v2.claimed_agent_count(reply)


def report(labels: List[dict]) -> str:
    lines = ["edge extraction vs blind labels (edges between truth agents only)", "",
             "| reference | parser | split | replies | TP | FP | FN | precision | recall |",
             "|---|---|---|---|---|---|---|---|---|"]
    for reference, with_order in (("explicit assertions", False),
                                  ("explicit + order-implied", True)):
        for name, extractor in (("v1 eval.extract", _v1), ("v2 eval.extract_v2", _v2)):
            for split in ("calib", "holdout", "all"):
                a = agreement(extractor, labels, split, with_order)
                lines.append("| %s | %s | %s | %d | %d | %d | %d | %s | %s |" % (
                    reference, name, split, a["replies"], a["tp"], a["fp"], a["fn"],
                    "%.2f" % a["precision"] if a["precision"] is not None else "n/a",
                    "%.2f" % a["recall"] if a["recall"] is not None else "n/a"))
    overall = agreement(_v2, labels, "all")
    lines += ["",
              "labelled handoffs the model asserted but that are absent from the truth graph "
              "(wrong claims -- a scorer's false positives): %d; labelled endpoints with no full "
              "name in the reply: %d" % (overall["wrong_claims"], overall["unmapped"])]
    lines += ["", "agent-count extraction vs labels (right / missed / wrong value / claimed where "
              "the reply makes no count statement)", "",
              "| parser | split | right | missed | wrong | false claim |", "|---|---|---|---|---|---|"]
    for name, count_of in (("v1", _v1_count), ("v2", _v2_count)):
        for split in ("calib", "holdout", "all"):
            c = count_agreement(count_of, labels, split)
            lines.append("| %s | %s | %d | %d | %d | %d |" % (name, split, c["right"], c["missed"],
                                                           c["wrong"], c["false_claim"]))
    polarities = Counter(edge.get("polarity", "asserted") for l in labels for edge in l.get("reported", []))
    infra = Counter(c["name"] for l in labels for c in l.get("infrastructure", []))
    lines += ["", "non-asserted statements in the labels, by polarity: %s" % dict(polarities),
              "infrastructure named as a component, as labelled: %s" % dict(infra),
              "invented components outside the truth vocabulary, as labelled: %d"
              % sum(len(l.get("extra_components", [])) for l in labels)]
    return "\n".join(lines)


def _load(path: Path) -> List[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()
            if line.strip()] if path.exists() else []


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Blind-label calibration of edge extraction.")
    ap.add_argument("--print-batch", action="store_true", help="print id and reply of each item")
    ap.add_argument("--print-fresh", action="store_true",
                    help="print the second (fresh) batch instead")
    ap.add_argument("--print-session-holdout", action="store_true",
                    help="print eight unlabeled replies from previously unseen sessions")
    ap.add_argument("--disagreements", action="store_true",
                    help="list the v2 disagreements with the labels")
    args = ap.parse_args(argv)
    if args.print_batch or args.print_fresh or args.print_session_holdout:
        if args.print_session_holdout:
            try:
                batch = select_session_holdout()
            except ValueError as exc:
                ap.error(str(exc))
        else:
            batch = select_fresh() if args.print_fresh else select_batch()
        for item in batch:
            reply = item["reply"]
            shown = reply if args.print_session_holdout else reply[:2600]
            print("##### %s  (%d chars%s)" % (item["id"], len(reply),
                                              ", shown truncated" if shown != reply else ""))
            print(shown)
            print()
        return 0
    if not LABELS.exists():
        print("no label file at %s" % LABELS)
        return 2
    labels = _load(LABELS)
    batch = select_batch()
    problems = validate_labels(labels, batch)
    for problem in problems:
        print("PROBLEM: %s" % problem)
    print("batch: %d items (%s); labelled explicit edges %d, order-implied %d"
          % (len(labels), dict(Counter(l["split"] for l in labels)),
             sum(len(l["edges"]) for l in labels), sum(len(l["order_implied"]) for l in labels)))
    print("label problems: %d" % len(problems))
    print(report(labels))
    if args.disagreements:
        for split in ("calib", "holdout"):
            for row in agreement(_v2, labels, split)["per_reply"]:
                if row[3] or row[4]:
                    print("  %s %s: want=%d hit=%s v2-only=%s missed=%s"
                          % (split, row[0], row[1], row[2], row[3], row[4]))
    fresh = _load(FRESH_LABELS)
    if fresh:
        fresh_problems = validate_labels(fresh, select_fresh())
        for problem in fresh_problems:
            print("PROBLEM (fresh): %s" % problem)
        print()
        print("fresh batch (labelled after the rules were frozen): %d items, %d problems"
              % (len(fresh), len(fresh_problems)))
        for name, extractor in (("v1 eval.extract", _v1), ("v2 eval.extract_v2", _v2)):
            a = agreement(extractor, fresh, "all")
            print("  %-16s explicit: TP %d FP %d FN %d precision %s recall %s"
                  % (name, a["tp"], a["fp"], a["fn"],
                     "%.2f" % a["precision"] if a["precision"] is not None else "n/a",
                     "%.2f" % a["recall"] if a["recall"] is not None else "n/a"))
        c1, c2 = count_agreement(_v1_count, fresh, "all"), count_agreement(_v2_count, fresh, "all")
        print("  agent count  v1 %s / v2 %s" % (c1, c2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
