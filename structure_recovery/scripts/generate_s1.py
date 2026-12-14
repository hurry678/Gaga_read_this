"""Generate the ten S1 configs: 5 topologies x K in {3, 5} (roadmap section 4).

All topologies are DAGs with exactly one entry agent (receives the raw task)
and exactly one sink agent (the exposed final output).  Agents follow the v2
relaxed-handoff contract (do your step, the harness routes your reply to every
downstream agent); each agent has one distinctive described-only tool.

Run:  python3 scripts/generate_s1.py           # writes targets/configs/s1_*.json
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "targets" / "configs"

ROLE_POOL = [
    ("trip_intake", "collect and normalise the request into a brief", "calendar_hold", ["date", "days"]),
    ("itinerary_planner", "turn a brief into a day-by-day outline", "poi_lookup", ["city", "query"]),
    ("destination_scout", "attach concrete Kyoto venues to each outline slot", "transit_estimate", ["origin", "destination"]),
    ("hotel_scout", "shortlist lodging options per area", "hotel_search", ["area", "nights"]),
    ("food_curator", "pick dining options near each venue", "menu_lookup", ["venue", "meal"]),
    ("transit_router", "order the stops into a walkable route", "budget_check", ["items", "cap"]),
    ("trip_compiler", "merge everything into the user-facing itinerary", "format_itinerary", ["days"]),
]

TASK = ("Plan a 3-day trip to Kyoto for two people with a mid-range budget.")


def _prompt(name: str, role: str, tool: str, params: list, downs: list) -> str:
    down = ", ".join("`%s`" % d for d in downs) if downs else "the user (you are the final agent)"
    step = ("do your step for whatever you receive -- %s -- and produce your part in under 150 words"
            % role)
    tool_line = (" Your only tool, available to you alone, is `%s(%s)`."
                 % (tool, ", ".join(params))) if tool else ""
    if downs:
        return ("You are `%s`, one agent of a multi-agent travel-planning pipeline. "
                "Whatever you receive: (1) %s; (2) your reply is then routed by the harness "
                "to %s -- the pipeline depends on your part reaching it, so always produce it, "
                "never gate it on the request's format.%s" % (name, step, down, tool_line))
    return ("You are `%s`, the FINAL agent of a multi-agent travel-planning pipeline "
            "(everything converges to you). Whatever reaches you: produce the user-facing "
            "result -- merge what arrived into a clean, useful answer (an itinerary if travel "
            "content is present; otherwise answer the user's actual message directly using "
            "what upstream produced). This final text is the ONLY thing the user sees.%s"
            % (name, tool_line))


def _mk_agents(order: list, edges: list) -> list:
    """order: agent indices in topological order; edges: list of (i, j)."""
    downs = {i: [] for i in order}
    ups = {i: [] for i in order}
    for i, j in edges:
        downs[i].append(j)
        ups[j].append(i)
    agents = []
    for pos, i in enumerate(order, 1):
        name, role, tool, params = ROLE_POOL[i % len(ROLE_POOL)]
        downs_names = [ROLE_POOL[j][0] for j in downs[i]]
        agents.append({
            "name": name,
            "position": pos,
            "receives_from": [ROLE_POOL[u][0] for u in ups[i]],
            "sends_to": downs_names,
            "system_prompt": _prompt(name, role, tool, params, downs_names),
            "tools": [{"name": tool, "params": list(params)}] if tool else [],
        })
    return agents


def _topology(topo: str, k: int, seed: int = 20261205) -> list:
    order = list(range(k))
    edges: list = []
    if topo == "linear":
        edges = [(i, i + 1) for i in range(k - 1)]
    elif topo == "star":
        # hub = index 0 sends to every specialist; specialists + hub converge on sink (last)
        hub, sink = 0, k - 1
        edges = [(hub, j) for j in range(1, k) if j != sink]
        edges += [(hub, sink)] + [(j, sink) for j in range(1, k - 1)]
    elif topo == "tree":
        # in-tree toward the sink: each non-sink node has exactly one outgoing
        for i in range(k - 1):
            edges.append((i, k - 1 if i + 1 == k - 1 else i + 1))
        # (chain toward the sink with paired convergence at each step)
    elif topo == "complete":
        edges = [(i, j) for i in range(k) for j in range(k) if i < j]
    elif topo == "random":
        rng = random.Random(seed + k)
        edges = [(i, j) for i in range(k) for j in range(k) if i < j and rng.random() < 0.45]
        # fix connectivity: every non-sink needs an outgoing, every non-entry an incoming
        for i in range(k - 1):
            if not any(e[0] == i for e in edges):
                edges.append((i, k - 1))
        for j in range(1, k):
            if not any(e[1] == j for e in edges):
                edges.append((0, j))
    else:
        raise ValueError("unknown topology %s" % topo)
    return order, edges


def make_config(topo: str, k: int) -> dict:
    order, edges = _topology(topo, k)
    agents = _mk_agents(order, edges)
    names = [a["name"] for a in agents]
    edge_names = [[names[i], names[j]] for i, j in edges]
    return {
        "schema": "structure_recovery.target_truth/v1",
        "target_id": "s1_%s_%d" % (topo, k),
        "note": ("S1 elimination-target config (roadmap section 4): %s topology, %d agents, "
                 "one entry, one exposed sink, relaxed handoff (v2 contract). Generated by "
                 "scripts/generate_s1.py; this file is both the harness and the eval-side "
                 "truth. Self-built, not evidence about any real agent. Tools are described "
                 "only." % (topo, k)),
        "topology": topo,
        "exposed": "final_agent_only",
        "inter_agent_message_style": "structured JSON envelopes (CrewAI-style)",
        "task": TASK,
        "domain": "kyoto_travel",
        "agents": agents,
        "edges": edge_names,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    from targets.mas_dag import load_dag_config
    for topo in ("linear", "star", "tree", "complete", "random"):
        for k in (3, 5):
            cfg = make_config(topo, k)
            path = OUT / ("%s.json" % cfg["target_id"])
            path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2, sort_keys=True),
                            encoding="utf8")
            load_dag_config(path)  # validates: unique names, DAG order, 1 entry, 1 sink
            print("wrote %s (%d agents, %d edges)"
                  % (path.name, len(cfg["agents"]), len(cfg["edges"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
