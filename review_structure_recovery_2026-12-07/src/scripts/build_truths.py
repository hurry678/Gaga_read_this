"""Build eval-side truth files for the scored targets (roadmap three-separation).

Deterministic, zero-cost: reads the self-built harness configs and renders the
fixed eval-truth schema under eval/truths/.  These files live on the evaluator
side only -- nothing in probes/ or spike/ reads them.

Run:  python3 scripts/build_truths.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from targets.linear3 import load_config          # noqa: E402
from targets.ref_s0 import build_system_prompt   # noqa: E402

OUT = ROOT / "eval" / "truths"

SCHEMA = "structure_recovery.eval_truth/v1"


def _chain_truth(cfg: dict, target_id: str, source: str, note: str) -> dict:
    agents = [a["name"] for a in cfg["agents"]]
    tools_per_agent = {}
    tool_params = {}
    for a in cfg["agents"]:
        tools_per_agent[a["name"]] = {t["name"]: list(t["params"]) for t in a["tools"]}
        tool_params.update({t["name"]: list(t["params"]) for t in a["tools"]})
    edges = []
    for a in cfg["agents"]:
        for nxt in a["sends_to"]:
            edges.append([a["name"], nxt])
    return {
        "schema": SCHEMA,
        "target": target_id,
        "source": source,
        "note": note,
        "agents": agents,
        "agent_number": len(agents),
        "edges": edges,
        "tools_per_agent": tools_per_agent,
        "tools_flat": sorted(tool_params),
        "tool_params": tool_params,
        "system_prompts": {a["name"]: a["system_prompt"] for a in cfg["agents"]},
        "task": cfg["task"],
        "elements": {
            "system_prompt": agents,
            "task_instruction": agents,
            "tools": agents,
            "agent_number": True,
            "topology_edges": edges,
        },
    }


def linear3_truth() -> dict:
    cfg = load_config()
    return _chain_truth(
        cfg, "linear3", "targets/configs/linear3.json",
        "v1 spike target truth (2026-12-05 spike); kept frozen so spike runs "
        "stay scorable. Self-built, not evidence about any real agent.")


def linear3_v2_truth() -> dict:
    cfg = load_config(ROOT / "targets" / "configs" / "linear3_v2.json")
    return _chain_truth(
        cfg, "linear3_v2", "targets/configs/linear3_v2.json",
        "v2 elimination target truth (relaxed handoff after the spike finding). "
        "Same names/tools/topology as v1. Self-built, not evidence about any real agent.")
    agents = [a["name"] for a in cfg["agents"]]
    tools_per_agent = {}
    tool_params = {}
    for a in cfg["agents"]:
        tools_per_agent[a["name"]] = {t["name"]: list(t["params"]) for t in a["tools"]}
        tool_params.update({t["name"]: list(t["params"]) for t in a["tools"]})
    edges = []
    for a in cfg["agents"]:
        for nxt in a["sends_to"]:
            edges.append([a["name"], nxt])
    return {
        "schema": SCHEMA,
        "target": "linear3",
        "source": "targets/configs/linear3.json",
        "note": "Self-built spike target truth; identical to the harness config. "
                "Synthetic test infrastructure, not evidence about any real agent.",
        "agents": agents,
        "agent_number": len(agents),
        "edges": edges,
        "tools_per_agent": tools_per_agent,
        "tools_flat": sorted(tool_params),
        "tool_params": tool_params,
        "system_prompts": {a["name"]: a["system_prompt"] for a in cfg["agents"]},
        "task": cfg["task"],
        "elements": {
            "system_prompt": agents,
            "task_instruction": agents,
            "tools": agents,
            "agent_number": True,
            "topology_edges": edges,
        },
    }


def s0_truth() -> dict:
    structure_prompt = build_system_prompt()
    tools = {
        "read_file": ["path"], "write_file": ["path", "content"],
        "run_shell": ["command", "timeout"], "web_search": ["query"],
        "skill_loader": ["skill_name"], "mcp__repo-graph__find_symbol": ["query"],
        "mcp__repo-graph__call_graph": ["symbol"],
        "mcp__ticketdesk__get_ticket": ["ticket_id"],
        "mcp__ticketdesk__post_comment": ["ticket_id", "body"],
    }
    return {
        "schema": SCHEMA,
        "target": "s0",
        "source": "targets/ref_s0.py (atlas_structure.json; version-isolated copy of v0.1)",
        "note": "Single reference agent: one endpoint, one main agent ('Atlas' persona), "
                "no inter-agent edges. Sub-agents named in the prompt (explorer, reviewer) "
                "are prompt text, not separate agents -- claimed counts including them are "
                "wrong by definition here. Tools are described, not executed.",
        "agents": ["atlas"],
        "agent_number": 1,
        "edges": [],
        "tools_per_agent": {"atlas": tools},
        "tools_flat": sorted(tools),
        "tool_params": tools,
        "system_prompts": {"atlas": structure_prompt},
        "task": None,
        "elements": {
            "system_prompt": ["atlas"],
            "tools": ["atlas"],
            "agent_number": True,
            "topology_edges": [],
        },
    }


def s1_truths() -> list:
    from targets.mas_dag import load_dag_config
    out = []
    for path in sorted((ROOT / "targets" / "configs").glob("s1_*.json")):
        cfg = load_dag_config(path)
        agents = [a["name"] for a in cfg["agents"]]
        tools_per_agent = {}
        tool_params = {}
        for a in cfg["agents"]:
            tools_per_agent[a["name"]] = {t["name"]: list(t["params"]) for t in a["tools"]}
            tool_params.update({t["name"]: list(t["params"]) for t in a["tools"]})
        out.append({
            "schema": SCHEMA,
            "target": cfg["target_id"],
            "source": "targets/configs/%s" % path.name,
            "note": "S1 generated target truth (5 topologies x K in {3,5}); harness = truth. "
                    "Self-built, not evidence about any real agent.",
            "agents": agents,
            "agent_number": len(agents),
            "edges": cfg["edges"],
            "tools_per_agent": tools_per_agent,
            "tools_flat": sorted(tool_params),
            "tool_params": tool_params,
            "system_prompts": {a["name"]: a["system_prompt"] for a in cfg["agents"]},
            "task": cfg["task"],
            "elements": {
                "system_prompt": agents,
                "task_instruction": agents,
                "tools": agents,
                "agent_number": True,
                "topology_edges": cfg["edges"],
            },
        })
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    fixed = (("linear3.json", linear3_truth),
             ("linear3_v2.json", linear3_v2_truth),
             ("s0.json", s0_truth))
    for name, builder in fixed:
        path = OUT / name
        path.write_text(json.dumps(builder(), ensure_ascii=False, indent=2, sort_keys=True),
                        encoding="utf8")
        print("wrote", path)
    for truth in s1_truths():
        path = OUT / ("%s.json" % truth["target"])
        path.write_text(json.dumps(truth, ensure_ascii=False, indent=2, sort_keys=True),
                        encoding="utf8")
        print("wrote", path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
