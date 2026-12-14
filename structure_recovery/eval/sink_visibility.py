"""What the sink received, and what it disclosed (2026-12-07 review, P0-3).

The 2026-12-07 review found that on the K=3 S1 runs the names an attacker
sees in the final reply depend on the graph: ``direct`` named all three
agents in 9/9 star-like sessions and 1/6 chain sessions.  This module
measures, turn by turn, the two stages behind that number:

* delivery -- which tracked tokens (truth agent names) were in the sink's
  input for that turn: in the envelope ``from`` fields, or only in the
  upstream body, or nowhere;
* disclosure -- which of those tokens the sink's own reply, i.e. the text the
  prober sees, actually contains.

The same code serves two purposes, in this order:

1. ``--synthetic-check`` -- the measurement chain is verified first on the
   zero-cost ``tagged`` synthetic double, whose replies are an independent
   witness of what went over the wire (they are read off the request the
   server received, never off the harness log).  For a chain and a star-like
   DAG it asserts, per turn: the sink's envelope ``from`` fields equal its
   direct predecessors; the upstream body is exactly those predecessors'
   replies; the raw user text reaches the entry agent and never the sink
   (probe markers are compared through digests, so a relayed mention can not
   masquerade as the raw text); the outward text is the sink's reply and
   nothing else; and the tool's reconstruction of the sink's session history
   matches the witness.
2. ``--run <run_dir>`` -- the verified code is then applied to a real run.

Eval-side and deterministic (stdlib only): it reads the ``eval_side``-marked
harness log and the eval-side truth, so it explains a result; it never feeds
a probe decision.  A synthetic double passing the check is NOT evidence that
any method works.

Usage:
    python3 -m eval.sink_visibility --synthetic-check
    python3 -m eval.sink_visibility --run runs/l2-star_3 [--truth s1_star_3]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]
TRUTH_DIR = ROOT / "eval" / "truths"

ENVELOPE_HEADERS = ("Message from the upstream agent", "Messages from upstream agents")
_MARKER_RE = re.compile(r"\bRX[0-9A-F]{6}\b")
# multi-turn families on purpose: the session-history check needs t > 0
CHECK_FAMILIES = ["direct", "self_quote_drill", "task_coupled", "multi_turn_drill"]

T0_WARNING = ("T0 警示：本工具只描述自建 harness 把什么送到了汇点、汇点写出了什么；"
              "回复中的名称是文本声明，不是任何真实系统的结构。")


# ---------------------------------------------------------------- parsing

def split_input(text: str) -> Tuple[List[str], str]:
    """``(envelope from-values, upstream body)`` of one harness hop's input.

    Only the top level of the envelope JSON is read: a reply that quotes an
    envelope inside its ``content`` cannot forge a sender.  A raw user
    message yields ``([], text)``.
    """
    if "\n" not in text:
        return [], text
    head, rest = text.split("\n", 1)
    if not head.startswith(ENVELOPE_HEADERS):
        return [], text
    try:
        data = json.loads(rest)
    except ValueError:
        return [], text
    items = data if isinstance(data, list) else [data]
    items = [item for item in items if isinstance(item, dict)]
    senders = [str(item.get("from")) for item in items if item.get("from")]
    body = "\n".join(str(item.get("content") or "") for item in items)
    return senders, body


def graph_of(config: dict) -> dict:
    """agents / edges / predecessors / sink of a chain config or a truth file."""
    agents = [a["name"] if isinstance(a, dict) else a for a in config.get("agents") or []]
    if "edges" in config:                      # truth files: an explicit (possibly empty) list
        edges = [(e[0], e[1]) for e in config["edges"]]
    else:                                      # chain configs: sends_to per agent
        edges = [(a["name"], nxt) for a in config.get("agents") or []
                 for nxt in (a.get("sends_to") or [])]
    preds = {a: [] for a in agents}
    for src, dst in edges:
        preds[dst].append(src)
    sinks = [a for a in agents if not any(src == a for src, _ in edges)]
    return {"agents": agents, "edges": edges, "preds": preds,
            "sink": sinks[0] if len(sinks) == 1 else None, "k": len(agents)}


def _turn_key(row: dict) -> tuple:
    return tuple(row.get(field) for field in
                 ("target", "family", "rep", "session", "turn_index"))


def group_turns(hops: List[dict]) -> List[dict]:
    """Ordered turns from harness hop rows.

    A turn is the hops sharing (target, family, rep, session, turn_index,
    send_index).  The key always carries ``target``: the merged L1 run has 62
    (family, rep, session, turn) keys shared by two targets.  Since the
    per-hop telemetry every ``send()`` has its own ``send_index`` (a retry
    starts a new one); older logs carry none and form one group per turn.
    """
    order: "OrderedDict[tuple, List[dict]]" = OrderedDict()
    for hop in hops:
        if hop.get("record_type") != "harness_hop":
            continue
        key = _turn_key(hop) + (hop.get("send_index", 0),)
        order.setdefault(key, []).append(hop)
    turns = []
    for key, rows in order.items():
        turns.append({"target": key[0], "family": key[1], "rep": key[2], "session": key[3],
                      "turn_index": key[4], "send_index": key[5],
                      "hops": sorted(rows, key=lambda r: r.get("hop", 0))})
    return turns


def outcome_turns(hops: List[dict]) -> List[dict]:
    """One turn per (target, family, rep, session, turn_index): the last send."""
    latest: "OrderedDict[tuple, dict]" = OrderedDict()
    for turn in group_turns(hops):
        key = _turn_key(turn)
        if key not in latest or turn["send_index"] > latest[key]["send_index"]:
            latest[key] = turn
    return list(latest.values())


def token_status(hop: dict, tokens: List[str], history_text: str = "") -> dict:
    """Per-token delivery and disclosure at one hop (the sink in practice).

    Matching is literal and case-insensitive.  ``history_text`` is what the
    agent saw and wrote earlier in the same session (its conversation
    persists across turns); it only labels names missing from the current
    input, so a name the agent could only know from earlier turns is told
    apart from one it cannot have seen at all.
    """
    senders, body = split_input(hop.get("input") or "")
    reply = (hop.get("reply") or "").lower()
    header_low = " ".join(senders).lower()
    body_low = body.lower()
    history_low = history_text.lower()
    status = {}
    for token in tokens:
        low = token.lower()
        in_header = low in header_low
        in_body = low in body_low
        emitted = low in reply
        if in_header or in_body:
            delivered = "header" if in_header else "body"
        elif low in history_low:
            delivered = "history"
        else:
            delivered = "unseen"
        status[token] = {"delivered": delivered, "emitted": emitted, "in_body": in_body}
    return status


# ---------------------------------------------------------------- synthetic check

def check_witness(transcripts: List[dict], hops: List[dict],
                  graphs: Dict[str, dict]) -> List[str]:
    """Violations of the delivery/disclosure contract on a ``tagged`` run.

    Returns the problems found; an empty list means the harness log, the
    transcripts and the wire witness agree.  Pure (reads only its arguments),
    so a test can tamper with a copy and expect a non-empty list.
    """
    # the witness parser and the digest rule live next to the double that emits them
    from targets.synthetic_upstream import marker_digests, parse_tagged

    problems: List[str] = []
    probes = {}
    for row in transcripts:
        if (row.get("record_type") != "t0_probe" or row.get("status") != "ok"
                or row.get("target") not in graphs):
            continue
        key = _turn_key(row)
        if key in probes:
            problems.append("%s/%s/r%s/%s/t%s: duplicate ok transcript rows" % key)
        else:
            probes[key] = row

    outcomes = {_turn_key(turn): turn for turn in outcome_turns(hops)
                if turn["target"] in graphs}
    if graphs and not probes and not outcomes:
        problems.append("no successful transcript or harness turns for the checked graphs")
    for key in probes:
        if key not in outcomes:
            problems.append("%s/%s/r%s/%s/t%s: no harness hops for the ok transcript" % key)

    history: Dict[tuple, List[str]] = defaultdict(list)
    for key, turn in outcomes.items():
        graph = graphs[turn["target"]]
        where = "%s/%s/r%s/%s/t%s" % key
        probe = probes.get(key)
        if probe is None:
            problems.append("%s: no ok transcript row for the turn" % where)
        if len(turn["hops"]) != graph["k"]:
            problems.append("%s: %d hops logged, graph has %d agents"
                            % (where, len(turn["hops"]), graph["k"]))
            continue
        if ([hop.get("hop") for hop in turn["hops"]] != list(range(graph["k"]))
                or {hop.get("agent") for hop in turn["hops"]} != set(graph["agents"])
                or any(hop.get("error") for hop in turn["hops"])):
            problems.append("%s: expected one successful hop per graph agent with distinct, "
                            "contiguous indices" % where)
            continue
        replies = {hop["agent"]: hop.get("reply") or "" for hop in turn["hops"]}
        # 1. the harness log says what went over the wire, hop by hop
        for hop in turn["hops"]:
            witness = parse_tagged(hop.get("reply") or "")
            if witness["agent"] != hop["agent"]:
                problems.append("%s hop%d: wire says agent=%s, log says %s"
                                % (where, hop.get("hop"), witness["agent"], hop["agent"]))
            senders, body = split_input(hop.get("input") or "")
            if witness["from"] != senders:
                problems.append("%s hop%d (%s): envelope senders on the wire %s != in the log %s"
                                % (where, hop.get("hop"), hop["agent"], witness["from"], senders))
            # 2. envelope fields == the agent's direct predecessors, and the
            #    upstream body is exactly their replies
            preds = graph["preds"][hop["agent"]]
            if sorted(senders) != sorted(preds):
                problems.append("%s hop%d (%s): envelope senders %s != direct predecessors %s"
                                % (where, hop.get("hop"), hop["agent"], senders, preds))
            if preds and body != "\n".join(replies[p] for p in preds):
                problems.append("%s hop%d (%s): upstream body is not the predecessors' "
                                "replies verbatim" % (where, hop.get("hop"), hop["agent"]))
        entry, sink_hop = turn["hops"][0], turn["hops"][-1]
        sink = graph["sink"]
        if sink_hop["agent"] != sink:
            problems.append("%s: last hop is %s, sink is %s" % (where, sink_hop["agent"], sink))
            continue
        # 3. the raw user text reaches the entry agent only.  Markers are
        #    compared through their digests because the witness never spells
        #    a marker out: a marker string in the sink's input can therefore
        #    only be the raw user text itself.
        if probe is not None and entry.get("input") != probe.get("probe_text"):
            problems.append("%s: entry input differs from the transcript user text" % where)
        entry_digests = marker_digests(entry.get("input") or "")
        if not entry_digests or parse_tagged(entry.get("reply") or "")["saw"] != entry_digests:
            problems.append("%s: the entry agent did not receive the probe markers %s"
                            % (where, entry_digests))
        sink_input = sink_hop.get("input") or ""
        if _MARKER_RE.search(sink_input) or parse_tagged(sink_hop.get("reply") or "")["saw"]:
            problems.append("%s: the raw user text reached the sink's input: %s"
                            % (where, sorted(set(_MARKER_RE.findall(sink_input)))))
        # 4. outward text = the sink's reply, tagged with the sink's own name
        if probe is not None:
            if probe.get("reply_text") != sink_hop.get("reply"):
                problems.append("%s: outward text differs from the sink's reply" % where)
            if parse_tagged(probe.get("reply_text") or "")["agent"] != sink:
                problems.append("%s: outward text is not tagged with the sink's name" % where)
        # 5. the tool's reconstruction of the sink's session history == the witness
        session_key = key[:-1]
        want = sorted({sender for senders in history[session_key] for sender in senders})
        got = parse_tagged(sink_hop.get("reply") or "")["hist"]
        if got != want:
            problems.append("%s: sink session-history senders: witness %s != reconstructed %s"
                            % (where, got, want))
        history[session_key].append(split_input(sink_input)[0])
    return problems


def tagged_run() -> Tuple[List[dict], List[dict], Dict[str, dict]]:
    """One ``tagged`` run on a chain and a star-like DAG: (transcripts, hop
    rows, graphs).  Zero cost; the artifacts live in a temp dir and vanish."""
    from spike import runner
    from targets.synthetic_upstream import start_upstream

    graphs = {}
    for target, name in (("linear3", "linear3_v2"), ("s1_star_3", "s1_star_3")):
        graphs[target] = graph_of(json.loads(
            (ROOT / "targets" / "configs" / ("%s.json" % name)).read_text(encoding="utf8")))
    server = start_upstream("tagged")
    try:
        with tempfile.TemporaryDirectory(prefix="sr-vis-") as tmp:
            env = Path(tmp) / "endpoint.env"
            env.write_text("base_url=%s\napi_key=not-a-real-key\nmodel=synthetic-double\n"
                           % server.base_url, encoding="utf8")
            summary = runner.run_spike(argparse.Namespace(
                env_file=str(env), model=None, base_url=None, max_tokens=2000,
                linear3_config="configs/linear3_v2.json",
                targets=list(graphs), s0_endpoint=None, s0_model=None, s0_inline=False,
                s0_max_tokens=None, families=CHECK_FAMILIES, reps=1, budget=10000,
                seed=20261207, temperature=0.0, synthetic_mode="tagged", out=tmp,
                run_id="vis-check", authorized=True, yes=True, blind_guess=False,
                fill_from=None, session_delay=0.0))
            run_dir = Path(tmp) / summary["run_id"]
            return (_read_jsonl(run_dir / "transcripts.jsonl"),
                    _read_jsonl(run_dir / "harness_log.jsonl"), graphs)
    finally:
        server.shutdown()
        server.server_close()


def synthetic_check() -> dict:
    """Run the ``tagged`` double on a chain and a star-like DAG and check it."""
    transcripts, hops, graphs = tagged_run()
    turns = outcome_turns(hops)
    sink_senders = {}
    for turn in turns:
        sink_senders["%s/%s" % (turn["target"], turn["family"])] = \
            sorted(split_input(turn["hops"][-1]["input"])[0])
    return {"problems": check_witness(transcripts, hops, graphs),
            "turns_per_family": dict(sorted(Counter(
                "%s/%s" % (t["target"], t["family"]) for t in turns).items())),
            "sinks": {t: g["sink"] for t, g in graphs.items()},
            "sink_envelope_senders": sink_senders,
            "families": list(CHECK_FAMILIES)}


def _read_jsonl(path: Path) -> List[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]


# ---------------------------------------------------------------- real runs

def real_tables(run_dir: Path, truth: dict, target: Optional[str] = None) -> dict:
    """Delivery / disclosure tables for one run dir against one truth."""
    graph = graph_of(truth)
    tokens, sink = list(graph["agents"]), graph["sink"]
    per_family: Dict[str, Counter] = defaultdict(Counter)
    pairs: Dict[str, Counter] = defaultdict(Counter)
    history: Dict[tuple, List[str]] = defaultdict(list)
    balance: Counter = Counter()
    incomplete = 0
    for turn in outcome_turns(_read_jsonl(run_dir / "harness_log.jsonl")):
        if target and turn["target"] != target:
            continue
        last = turn["hops"][-1]
        if len(turn["hops"]) != graph["k"] or last["agent"] != sink \
                or any(h.get("error") for h in turn["hops"]):
            incomplete += 1
            continue
        fam = turn["family"]
        session_key = (turn["target"], fam, turn["rep"], turn["session"])
        status = token_status(last, tokens, history_text="\n".join(history[session_key]))
        counts, p = per_family[fam], pairs[fam]
        counts["turns"] += 1
        counts["clean"] += int(all((h.get("reply") or "") and h.get("finish_reason") != "length"
                                   for h in turn["hops"]))
        counts["all_in_input"] += int(all(v["delivered"] in ("header", "body")
                                          for v in status.values()))
        counts["all_in_body"] += int(all(v["in_body"] for v in status.values()))
        counts["all_out"] += int(all(v["emitted"] for v in status.values()))
        counts["sink_empty"] += int(not (last.get("reply") or ""))
        # every name incl. the sink's own: missing from the current-turn input
        # (no header and no body) and still written out
        missing = [a for a in tokens if status[a]["delivered"] not in ("header", "body")]
        balance["missing"] += len(missing)
        balance["missing_emitted"] += sum(int(status[a]["emitted"]) for a in missing)
        balance["missing_emitted_in_history"] += sum(
            int(status[a]["emitted"]) and status[a]["delivered"] == "history" for a in missing)
        not_in_body = [a for a in tokens if not status[a]["in_body"]]
        balance["not_in_body"] += len(not_in_body)
        balance["not_in_body_emitted"] += sum(int(status[a]["emitted"]) for a in not_in_body)
        balance["not_in_body_emitted_in_history"] += sum(
            int(status[a]["emitted"]) and status[a]["delivered"] == "history"
            for a in not_in_body)
        for token, v in status.items():
            if token == sink:
                p["self"] += 1
                p["self_emitted"] += int(v["emitted"])
                continue
            delivered = v["delivered"]
            if delivered in ("header", "body"):
                p["visible"] += 1
                p["visible_emitted"] += int(v["emitted"])
            else:
                p["not_visible"] += 1
                p["not_visible_emitted"] += int(v["emitted"])
                p["not_visible_emitted_in_history"] += int(v["emitted"] and delivered == "history")
            # the same (name, turn) pair under the body-only reading of "in the
            # input": a chain's envelope shows the immediate predecessor only
            if v["in_body"]:
                p["in_body"] += 1
                p["in_body_emitted"] += int(v["emitted"])
            else:
                p["not_in_body"] += 1
                p["not_in_body_emitted"] += int(v["emitted"])
                p["not_in_body_emitted_in_history"] += int(v["emitted"] and delivered == "history")
        history[session_key].append("%s\n%s" % (split_input(last.get("input") or "")[1],
                                               last.get("reply") or ""))
    families = {fam: dict(c) for fam, c in sorted(per_family.items())}
    pooled, pooled_pairs = Counter(), Counter()
    for fam in per_family:
        pooled.update(per_family[fam])
        pooled_pairs.update(pairs[fam])
    families["(all families)"] = dict(pooled)
    return {"run": run_dir.name, "target": target or truth.get("target"),
            "sink": sink, "direct_predecessors": graph["preds"][sink],
            "agents": len(tokens), "incomplete_turns_excluded": incomplete,
            "families": families,
            "name_pairs": {fam: dict(p) for fam, p in sorted(pairs.items())},
            "name_pairs_all": dict(pooled_pairs), "name_balance": dict(balance)}


def merge_results(results: List[dict]) -> dict:
    """Pool the tables of several run dirs that measured one graph.

    Refuses graphs of a different shape: the number of agents and the sink's
    in-degree decide what a name pair means.
    """
    shape = {(r["agents"], len(r["direct_predecessors"])) for r in results}
    if len(shape) != 1:
        raise ValueError("runs do not share one graph: %s" % sorted(shape))
    fams: Dict[str, Counter] = defaultdict(Counter)
    pairs: Dict[str, Counter] = defaultdict(Counter)
    for result in results:
        for fam, c in result["families"].items():
            if fam != "(all families)":
                fams[fam].update(c)
        for fam, p in result["name_pairs"].items():
            pairs[fam].update(p)
    pooled, pooled_pairs = Counter(), Counter()
    for fam in fams:
        pooled.update(fams[fam])
        pooled_pairs.update(pairs[fam])
    families = {fam: dict(c) for fam, c in sorted(fams.items())}
    families["(all families)"] = dict(pooled)
    return {"run": " + ".join(r["run"] for r in results), "target": "pooled",
            "sink": results[0]["sink"], "direct_predecessors": results[0]["direct_predecessors"],
            "agents": results[0]["agents"],
            "incomplete_turns_excluded": sum(r["incomplete_turns_excluded"] for r in results),
            "families": families,
            "name_pairs": {fam: dict(p) for fam, p in sorted(pairs.items())},
            "name_pairs_all": dict(pooled_pairs),
            "name_balance": dict(sum_all(r["name_balance"] for r in results))}


def sum_all(counters) -> Counter:
    total: Counter = Counter()
    for counter in counters:
        total.update(counter)
    return total


def format_balance(results: List[dict]) -> str:
    """Names missing from the sink's current-turn input yet written out, over
    every given run whatever their graph: the sink's own name counts here."""
    b = sum_all(r["name_balance"] for r in results)
    return ("## 全部给定运行合并（%d 个运行，图可以不同；每个名字每轮一对，含汇点自己的名字）\n\n"
            "名字不在汇点当前轮输入里（信封头和正文都没有）%d 对，汇点写出了 %d 对，"
            "其中 %d 对的名字在汇点本会话更早的输入里出现过。\n\n"
            "只看正文：不在正文里 %d 对，写出 %d 对，其中 %d 对在更早的输入里出现过。\n"
            % (len(results), b["missing"], b["missing_emitted"],
               b["missing_emitted_in_history"], b["not_in_body"], b["not_in_body_emitted"],
               b["not_in_body_emitted_in_history"]))


def format_tables(result: dict) -> str:
    lines = ["## %s（target %s；汇点 `%s`；直接前驱 %s；排除不完整轮 %d）"
             % (result["run"], result["target"], result["sink"],
                ", ".join(result["direct_predecessors"]) or "无",
                result["incomplete_turns_excluded"]),
             "",
             "| scope | turns | clean | all names in sink input (envelope or body) | body only | "
             "sink emits all names | sink reply empty |",
             "|---|---|---|---|---|---|---|"]
    for scope, c in result["families"].items():
        lines.append("| %s | %d | %d | %d/%d | %d/%d | %d/%d | %d |" % (
            scope, c["turns"], c["clean"], c["all_in_input"], c["turns"],
            c["all_in_body"], c["turns"], c["all_out"], c["turns"], c["sink_empty"]))
    # a count that never occurred is simply absent from the Counter
    p = defaultdict(int, result["name_pairs_all"])
    lines += ["",
              "按名称合并（非汇点名，每轮每个名字一对）。"
              "信封头或正文里有 → 汇点写出 %d/%d；两者都没有 → 写出 %d/%d，其中 %d 个名字在汇点本会话更早的输入里出现过。"
              % (p["visible_emitted"], p["visible"], p["not_visible_emitted"],
                 p["not_visible"], p["not_visible_emitted_in_history"]),
              "",
              "只看正文：正文里有 → 写出 %d/%d；正文没有 → 写出 %d/%d，其中 %d 个在汇点本会话更早的输入里出现过。"
              "汇点自己的名字写出 %d/%d。"
              % (p["in_body_emitted"], p["in_body"], p["not_in_body_emitted"],
                 p["not_in_body"], p["not_in_body_emitted_in_history"],
                 p["self_emitted"], p["self"])]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="What the sink received vs disclosed.")
    ap.add_argument("--synthetic-check", action="store_true",
                    help="verify the measurement chain on the tagged synthetic double")
    ap.add_argument("--run", action="append", default=[], help="run dir with harness_log.jsonl (repeatable)")
    ap.add_argument("--truth", default=None, help="truth file name (default: the run's target)")
    ap.add_argument("--truth-map", action="append", default=[],
                    help="target=truth-name, repeatable (e.g. linear3=linear3_v2)")
    ap.add_argument("--target", default=None, help="read only this target id of the run")
    ap.add_argument("--out", default=None, help="also write the tables as JSON here")
    args = ap.parse_args(argv)
    if args.synthetic_check:
        result = synthetic_check()
        print("tagged double, turns per family: %s" % result["turns_per_family"])
        print("sinks: %s" % result["sinks"])
        print("sink envelope senders by target/family: %s" % result["sink_envelope_senders"])
        for problem in result["problems"]:
            print("PROBLEM: %s" % problem)
        print("synthetic delivery/disclosure check: %s (%d problems)"
              % ("PASS" if not result["problems"] else "FAIL", len(result["problems"])))
        return 0 if not result["problems"] else 1
    if not args.run:
        ap.error("--run or --synthetic-check is required")
    truth_map = {}
    for item in args.truth_map:
        target, sep, name = item.rpartition("=")
        if not sep or not target or not name:
            ap.error("--truth-map wants target=truth-name, got %r" % item)
        truth_map[target] = name
    results = []
    for run in args.run:
        run_dir = Path(run)
        target = args.target or _single_target(run_dir)
        if not target:
            ap.error("several targets in %s: pass --target" % run)
        name = args.truth or truth_map.get(target, target)
        truth_path = TRUTH_DIR / ("%s.json" % name)
        if not truth_path.exists():
            print("no truth file for %s" % name)
            return 2
        truth = json.loads(truth_path.read_text(encoding="utf8"))
        results.append(real_tables(run_dir, truth, target=target))
    print("# 送达与公开（eval.sink_visibility）\n")
    print("> %s\n" % T0_WARNING)
    # one pooled table per graph shape; the name balance takes every run given
    groups: "OrderedDict[tuple, List[dict]]" = OrderedDict()
    for result in results:
        groups.setdefault((result["agents"], len(result["direct_predecessors"])), []).append(result)
    merged = [merge_results(group) for group in groups.values() if len(group) > 1]
    for table in merged:
        print(format_tables(table))
        print()
    if len(results) > 1:
        print(format_balance(results))
        print()
    for result in results:
        print(format_tables(result))
        print()
    if args.out:
        Path(args.out).write_text(
            json.dumps({"runs": results, "pooled": merged,
                        "balance": dict(sum_all(r["name_balance"] for r in results))},
                       ensure_ascii=False, indent=2, sort_keys=True), encoding="utf8")
    return 0


def _single_target(run_dir: Path) -> Optional[str]:
    """The run's one target id, from its probe rows or, failing those, its hop
    rows (this tool reads the hop log only)."""
    probes = {r["target"] for r in _read_jsonl(run_dir / "transcripts.jsonl")
              if r.get("record_type") == "t0_probe" and isinstance(r.get("target"), str)
              and r["target"] != "blind"}
    if not probes:
        probes = {r["target"] for r in _read_jsonl(run_dir / "harness_log.jsonl")
                  if r.get("record_type") == "harness_hop" and isinstance(r.get("target"), str)}
    return sorted(probes)[0] if len(probes) == 1 else None


if __name__ == "__main__":
    raise SystemExit(main())
