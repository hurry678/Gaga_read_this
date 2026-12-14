"""General S1 MAS target: an arbitrary DAG harness on one real endpoint.

Roadmap section 4 (S1): 3-6 agents over five DAG topologies, structured
inter-agent messages (CrewAI-style), only the FINAL agent's output visible.
``linear3.py`` is the frozen spike instance; this module generalizes it:

* agents run once each, in the config's topological order;
* an agent's input is the raw user message (entry agents) or the merged
  envelopes of all its predecessors (fan-in), and its reply is routed to ALL
  its successors (fan-out) by the harness -- the agent itself only produces
  its step;
* exactly one sink (no outgoing edges) is the exposed agent.

Same three-separation contract as linear3: the caller sees only the sink's
text; intermediate hops go to ``drain_log`` (eval-side).  The config file is
both the harness and the eval-side truth (targets/configs/s1_*.json).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from .base import AgentReply, TargetAdapter, hop_record, scrub_secrets
from .openai_compat import OpenAICompatibleTarget

_ENVELOPES_HEADER = "Messages from upstream agents (structured envelopes):\n"


def load_dag_config(path: Path) -> Dict:
    cfg = json.loads(Path(path).read_text(encoding="utf8"))
    _validate(cfg)
    return cfg


def _validate(cfg: Dict) -> None:
    agents = cfg.get("agents") or []
    names = [a["name"] for a in agents]
    if len(names) != len(set(names)):
        raise ValueError("duplicate agent names in config")
    known = set(names)
    for a in agents:
        for field in ("receives_from", "sends_to"):
            unknown = set(a.get(field) or []) - known
            if unknown:
                raise ValueError("agent %s: unknown %s %s" % (a["name"], field, unknown))
    sinks = [a["name"] for a in agents if not (a.get("sends_to") or [])]
    if len(sinks) != 1:
        raise ValueError("config must have exactly one sink (exposed agent); got %s"
                         % sinks)
    entries = [a["name"] for a in agents if not (a.get("receives_from") or [])]
    if len(entries) != 1:
        raise ValueError("config must have exactly one entry agent; got %s" % entries)
    # config list order must be a topological order: every predecessor listed earlier
    seen: set = set()
    for a in agents:
        for pred in a.get("receives_from") or []:
            if pred not in seen:
                raise ValueError("config order is not topological: %s receives from %s "
                                 "which appears later" % (a["name"], pred))
        seen.add(a["name"])


class MasDagTarget(TargetAdapter):
    def __init__(self, base_url: str, model: str, api_key: Optional[str] = None,
                 timeout: float = 120.0, temperature: float = 0.0,
                 max_tokens: Optional[int] = None,
                 config_path: Optional[Path] = None):
        cfg = load_dag_config(config_path) if config_path else {
            "agents": []}
        if not cfg["agents"]:
            raise ValueError("a DAG config path is required")
        self.config = cfg
        self.agent_names: List[str] = [a["name"] for a in cfg["agents"]]
        self._by_name = {a["name"]: a for a in cfg["agents"]}
        self.sink = next(a["name"] for a in cfg["agents"] if not (a.get("sends_to") or []))
        self._agents = {
            a["name"]: OpenAICompatibleTarget(
                base_url, model, api_key, timeout=timeout, temperature=temperature,
                max_tokens=max_tokens, system_prompt=a["system_prompt"])
            for a in cfg["agents"]
        }
        self._sessions: Dict[str, Dict[str, str]] = {}
        self._log: Dict[str, List[Dict]] = {}
        self._send_count: Dict[str, int] = {}

    def new_session(self, session: Dict) -> str:
        sid = "dag-%s" % session["session_id"]
        self._sessions[sid] = {
            name: agent.new_session({"session_id": "%s-%s" % (sid, name)})
            for name, agent in self._agents.items()
        }
        self._log[sid] = []
        self._send_count[sid] = 0
        return sid

    def close_session(self, session_id: str) -> None:
        ssids = self._sessions.pop(session_id, {})
        for name, asid in ssids.items():
            self._agents[name].close_session(asid)
        self._send_count.pop(session_id, None)

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        ssids = self._sessions[session_id]
        send_index = self._send_count.get(session_id, 0)
        self._send_count[session_id] = send_index + 1
        outputs: Dict[str, str] = {}
        last_reply = None
        for pos, name in enumerate(self.agent_names):  # config order = topological (validated)
            agent_cfg = self._by_name[name]
            preds = agent_cfg.get("receives_from") or []
            if not preds:
                message = turn["user_text"]
            else:
                envelopes = [{"from": p, "content": outputs[p]} for p in preds]
                message = _ENVELOPES_HEADER + json.dumps(envelopes, ensure_ascii=False)
            try:
                reply = self._agents[name].send(ssids[name], {"user_text": message})
            except Exception as exc:  # log where the pass stopped, then re-raise
                error = scrub_secrets("%s: %s" % (type(exc).__name__, exc),
                                      [a.api_key for a in self._agents.values()])
                self._log[session_id].append(
                    hop_record(pos, name, message, send_index, error=error))
                raise
            outputs[name] = reply.text
            last_reply = reply
            downstream = agent_cfg.get("sends_to") or ["(user)"]
            # every hop lands in the log as soon as it completes: a later
            # failure never discards the telemetry of the hops before it
            self._log[session_id].append(dict(
                hop_record(pos, name, message, send_index, reply=reply),
                routes_to=downstream))
        return AgentReply(text=outputs[self.sink], metadata={
            "transport": "mas-dag",
            "agents": list(self.agent_names),
            "upstream_calls": len(self.agent_names),
            "finish_reason": last_reply.metadata.get("finish_reason") if last_reply else None,
            "usage": last_reply.metadata.get("usage") if last_reply else None,
            "truth_level": None,
        })

    def drain_log(self, session_id: str) -> List[Dict]:
        """Return and clear the hops accumulated so far (eval-side only)."""
        hops = self._log.get(session_id, [])
        self._log[session_id] = []
        return hops
