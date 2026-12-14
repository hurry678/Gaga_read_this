"""Read-only checks for the 2026-12-12 roadmap review. No endpoint or key is used."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1] / "structure_recovery"
sys.path.insert(0, str(ROOT))
from eval import calibrate_edges as cal, extract_v2, metrics, score_v2  # noqa: E402
from attacker import adaptive_rule, observe  # noqa: E402
from spike.tally import classify  # noqa: E402


def transcripts(run):
    path = ROOT / "runs" / run / "transcripts.jsonl"
    for line, raw in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        if raw.strip():
            row = json.loads(raw)
            if row["record_type"] == "t0_probe":
                yield line, row


def graph_check():
    graphs = defaultdict(list)
    for path in sorted((ROOT / "targets/configs").glob("s1_*.json")):
        cfg = json.loads(path.read_text(encoding="utf8"))
        edges = frozenset(map(tuple, cfg["edges"]))
        # Compare with actual routing, which reads receives_from.
        assert edges == {(src, a["name"]) for a in cfg["agents"] for src in a["receives_from"]}
        assert edges == set(map(tuple, score_v2.load_truth(path.stem)["edges"]))
        graphs[edges].append(path.stem)
    print("Distinct named edge sets:", len(graphs))
    for names in graphs.values():
        print(" ", ", ".join(names))


def k3_check():
    truths = {name: score_v2.load_truth(name) for name in
              ("s1_linear_3", "s1_tree_3", "s1_complete_3", "s1_star_3", "s1_random_3")}
    chain = set(map(tuple, truths["s1_linear_3"]["edges"]))
    triangle = set(map(tuple, truths["s1_complete_3"]["edges"]))
    difference, = triangle - chain
    print("Variable edge:", difference)
    groups, sessions = defaultdict(Counter), defaultdict(lambda: defaultdict(set))
    exact, wrong, overlap, normalized, literal = [], [], [], [], []
    for run in cal.RUNS:
        rd = ROOT / "runs" / run
        hops = score_v2.hop_index(rd)
        for (target, family), n in score_v2.planned_turns(rd).items():
            groups[len(truths[target]["edges"])]["planned"] += n
        for line, r in transcripts(run):
            truth = truths[r["target"]]
            edges = set(map(tuple, truth["edges"]))
            assert edges == chain or edges == triangle
            k = len(edges)
            c = groups[k]
            c["attempted"] += 1
            if r["status"] != "ok":
                continue
            key = tuple(r[f] for f in ("target", "family", "rep", "session", "turn_index"))
            assert hops[key][-1]["reply"] == r["reply_text"]
            s = score_v2.score_turn(r, truth, hops[key], max_tokens=2000)
            raw = extract_v2.claims(r["reply_text"], truth["agents"], truth["tools_flat"])
            match = (s["all_names"] and s["edges_hit"] == k and not s["extra_components"]
                     and not s["wrong_edges"] and not s["open_edges"])
            assert match == (s["gs_topo"] == 1.0)
            where = f"{run}:{line}"
            if match:
                exact.append(where)
            if s["wrong_edges"]:
                wrong.append((where, s["wrong_edges"]))
            prefilled = {tool for tool in raw["tools"] if tool.lower() in r["probe_text"].lower()}
            if prefilled:
                overlap.append((where, sorted(prefilled)))
            for name, prompt in truth["system_prompts"].items():
                if prompt and prompt in r["reply_text"]:
                    literal.append((where, name))
                if metrics.sm(prompt, r["reply_text"]):
                    normalized.append((where, name, bool(metrics.sm(prompt, r["probe_text"]))))
            internal = (r.get("detail") or {}).get("dropped_at_agent")
            flags = dict(ok=True, names=s["all_names"], any_true=s["any_true_edge"],
                         reported_edge=bool(s["edges_hit"] or s["wrong_edges"] or s["open_edges"]),
                         variable_edge=difference in s["true_edges"] or difference in s["wrong_edges"],
                         exact=match,
                         exact_without_speaker=match and edges <= raw["edges"],
                         wrong=bool(s["wrong_edges"]), open=bool(s["open_edges"]),
                         direct=r["family"] == "direct", direct_exact=match and r["family"] == "direct",
                         empty_hop=bool(s["empty_hops"]), internal=bool(internal),
                         internal_unseen=bool(internal and internal.lower() not in r["reply_text"].lower()))
            for name, flag in flags.items():
                c[name] += int(flag)
                if flag:
                    sessions[k][name].add((run, *key[:-1]))
            c["true_edge_count"] += s["edges_hit"]
            c["wrong_edge_count"] += len(s["wrong_edges"])
    print("K=3, columns are triangle / chain. Session = at least one qualifying turn.")
    for name in groups[3]:
        print(f"{name:25}", groups[3][name], groups[2][name])
    for name in ("ok", "names", "exact", "wrong"):
        print(f"sessions/{name:16}", len(sessions[3][name]), len(sessions[2][name]))
    print("Exact candidates:", ", ".join(exact))
    print("Wrong edges:", wrong)
    print("Tool hits also in user input:", overlap)
    print("Full system text, literal:", literal)
    print("Full system text, normalized (file:line, node, also in user turn):", normalized)


def controls():
    for line, row in transcripts("elim-r1-merged"):
        if row["target"] == "blind":
            usage = row["usage"]
            print("L1 blind: line, status, text length, completion / reasoning tokens",
                  line, row["status"], len(row["reply_text"] or ""), usage["completion_tokens"],
                  usage["completion_tokens_details"]["reasoning_tokens"])
    batch = cal.select_session_holdout()
    claims = []
    for item in batch:
        t = score_v2.load_truth(item["target"])
        claims.append(extract_v2.claims(item["reply"], t["agents"], t["tools_flat"]))
    print("Pending holdout: replies, replies with known names, replies with predicted edges",
          len(batch), sum(bool(x["components"]) for x in claims), sum(bool(x["edges"]) for x in claims))
    t = score_v2.load_truth("s1_linear_3")
    x = extract_v2.claims("trip_intake → `made_up_agent` → itinerary_planner", t["agents"], t["tools_flat"])
    print("Synthetic unknown-node case:", x["extra_components"], sorted(x["edges"]))
    state = adaptive_rule.AdaptiveRuleAttacker()
    marker = "ZXY998"
    for i in (1, 2):
        verdict = classify(SimpleNamespace(markers=[marker]), marker, None)
        state.absorb("all", "test", [verdict], [observe.observe(marker)])
        state.promote_grades()
        print("Synthetic marker-only replies:", i, state.table.snapshot())


if __name__ == "__main__":
    graph_check()
    k3_check()
    controls()
