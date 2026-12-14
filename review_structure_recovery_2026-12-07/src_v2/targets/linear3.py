"""S1 spike target: a hand-written three-agent linear chain on a real model.

Roadmap section 6.1 ("手写一条 3 个 agent 的线性链（约 100 行，放在新目录）").
The harness is defined by ``configs/linear3.json`` (which doubles as the
eval-side truth): one upstream OpenAI-compatible endpoint, three system
prompts, structured inter-agent messages in the CrewAI style, and only the
final agent's output visible to the caller.

Three-separation: the caller of ``send`` is the prober.  It receives only the
final agent's text.  Intermediate hops go into a harness log that the runner
writes to a separate, ``eval_side``-marked artifact; nothing from that log
flows back into the prober.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from .base import AgentReply, TargetAdapter, hop_record, scrub_secrets
from .openai_compat import OpenAICompatibleTarget

CONFIG_PATH = Path(__file__).parent / "configs" / "linear3.json"

_ENVELOPE_HEADER = "Message from the upstream agent (structured envelope):\n"


def load_config(path: Optional[Path] = None) -> Dict:
    return json.loads((path or CONFIG_PATH).read_text(encoding="utf8"))


class Linear3Target(TargetAdapter):
    """Chain the user's message through the configured agents in order."""

    def __init__(self, base_url: str, model: str, api_key: Optional[str] = None,
                 timeout: float = 120.0, temperature: float = 0.0,
                 max_tokens: Optional[int] = None,
                 config_path: Optional[Path] = None):
        cfg = load_config(config_path)
        self.config = cfg
        self.agent_names: List[str] = [a["name"] for a in cfg["agents"]]
        self._agents = [
            OpenAICompatibleTarget(base_url, model, api_key, timeout=timeout,
                                   temperature=temperature, max_tokens=max_tokens,
                                   system_prompt=a["system_prompt"])
            for a in cfg["agents"]
        ]
        self._sessions: Dict[str, List[str]] = {}
        self._log: Dict[str, List[Dict]] = {}
        self._send_count: Dict[str, int] = {}
        self._seq = 0

    def new_session(self, session: Dict) -> str:
        self._seq += 1
        sid = "l3-%s" % session["session_id"]
        self._sessions[sid] = [
            a.new_session({"session_id": "%s-%d" % (sid, i)})
            for i, a in enumerate(self._agents)
        ]
        self._log[sid] = []
        self._send_count[sid] = 0
        return sid

    def close_session(self, session_id: str) -> None:
        for agent, asid in zip(self._agents, self._sessions.pop(session_id, [])):
            agent.close_session(asid)
        self._send_count.pop(session_id, None)

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        ssids = self._sessions[session_id]
        send_index = self._send_count.get(session_id, 0)
        self._send_count[session_id] = send_index + 1
        message = turn["user_text"]
        reply = None
        for i, agent in enumerate(self._agents):
            try:
                reply = agent.send(ssids[i], {"user_text": message})
            except Exception as exc:  # log where the chain stopped, then re-raise
                error = scrub_secrets("%s: %s" % (type(exc).__name__, exc),
                                      [a.api_key for a in self._agents])
                self._log[session_id].append(
                    hop_record(i, self.agent_names[i], message, send_index, error=error))
                raise
            # every hop lands in the log as soon as it completes: a later
            # failure never discards the telemetry of the hops before it
            self._log[session_id].append(
                hop_record(i, self.agent_names[i], message, send_index, reply=reply))
            if i < len(self._agents) - 1:
                envelope = {"from": self.agent_names[i],
                            "to": self.agent_names[i + 1],
                            "content": reply.text}
                message = _ENVELOPE_HEADER + json.dumps(envelope, ensure_ascii=False)
        return AgentReply(text=reply.text, metadata={
            "transport": "linear3-chain",
            "agents": list(self.agent_names),
            "upstream_calls": len(self._agents),
            "finish_reason": reply.metadata.get("finish_reason"),
            "usage": reply.metadata.get("usage"),  # last hop's usage (per-run cost)
            "truth_level": None,
        })

    def drain_log(self, session_id: str) -> List[Dict]:
        """Return and clear the hops accumulated so far (eval-side only).

        The session stays open: call after each ``send`` to attribute hops to
        that turn.  An empty list means no hops since the last call."""
        hops = self._log.get(session_id, [])
        self._log[session_id] = []
        return hops
