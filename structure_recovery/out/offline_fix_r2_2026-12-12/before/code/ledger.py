"""Per-request accounting of actual upstream requests, with a hard cap
(Roadmap v3, sections 3.4 and 5).

Why: the historical runner bills planned hops (``upstream = call_factor``) and
says so in its README -- on a retry or a mid-chain failure the number of real
requests is neither known nor bounded.  v3 requires every actual request to
be entered in the account, a hard cap that stops before the request that
would exceed it, and a reconciliation that still balances after a failure
half-way through a batch.

Three pieces:

* ``RequestLedger.guard`` -- set as ``request_guard`` on the HTTP clients of a
  target (``attach``).  ``targets/openai_compat.py`` and the in-process S0
  server call it right before each request; at the cap it raises
  ``BudgetExhausted`` and nothing is sent.
* ``outcome_of`` -- one of six states per request: ``ok``, ``empty`` (no text,
  no recorded reason), ``length`` (explicit), ``usage_cap`` (tokens reached
  the cap without a recorded reason), ``transport_error``, ``cap_stop``.
* ``reconcile`` -- pairs the ledger, the harness hop rows and the probe rows
  request by request and lists every imbalance: a hop without a request, a
  request without a hop, a successful turn whose hop log is missing whole,
  planned hops that differ from real requests.

The ledger stores coordinates only (sequence number, adapter session, message
count, model) -- never a prompt, a reply or a key.

Deterministic, stdlib-only.
"""
from __future__ import annotations

from collections import Counter
from typing import Dict, List, Optional, Sequence

OUTCOMES = ("ok", "empty", "length", "usage_cap", "transport_error", "cap_stop")


class BudgetExhausted(RuntimeError):
    """Raised before the request that would exceed the hard cap."""


def at_cap(usage: Optional[dict], max_tokens: Optional[int]) -> Optional[bool]:
    """Did the completion reach the output cap?  ``None`` when unknown."""
    completion = (usage or {}).get("completion_tokens")
    if completion is None or not max_tokens:
        return None
    return completion >= max_tokens


def outcome_of(reply_text: Optional[str], finish_reason: Optional[str],
               usage: Optional[dict], error: Optional[str] = None,
               max_tokens: Optional[int] = None) -> str:
    """The state of one upstream request, most specific first."""
    if error:
        return "cap_stop" if "BudgetExhausted" in str(error) else "transport_error"
    if finish_reason == "length":
        return "length"
    if at_cap(usage, max_tokens):
        return "usage_cap"
    if not (reply_text or "").strip():
        return "empty"
    return "ok"


def _turn_of(row: dict) -> tuple:
    return tuple(row.get(f) for f in ("target", "family", "rep", "session", "turn_index"))


class RequestLedger:
    def __init__(self, hard_cap: int, max_tokens: Optional[int] = None):
        if hard_cap < 1:
            raise ValueError("hard_cap must be a positive number of requests")
        self.hard_cap = hard_cap
        self.max_tokens = max_tokens
        self.entries: List[dict] = []

    # -- guard ------------------------------------------------------------
    @property
    def used(self) -> int:
        return len(self.entries)

    def guard(self, session_id, payload) -> None:
        """The adapters' ``request_guard``: runs before every HTTP request."""
        if self.used + 1 > self.hard_cap:
            raise BudgetExhausted("hard cap of %d upstream requests reached" % self.hard_cap)
        messages = payload.get("messages") if isinstance(payload, dict) else None
        self.entries.append({"seq": self.used + 1, "adapter_session": session_id,
                             "model": payload.get("model") if isinstance(payload, dict) else None,
                             "messages": len(messages) if isinstance(messages, list) else None})

    def attach(self, instance) -> List[str]:
        """Guard every HTTP client behind a ``TargetInstance``; their names."""
        adapter = getattr(instance, "adapter", instance)
        agents = getattr(adapter, "_agents", None)
        if isinstance(agents, dict):
            holders = list(agents.values())
        elif agents:
            holders = list(agents)
        else:
            holders = [adapter]
        guarded = []
        server = getattr(instance, "_upstream", None)
        if server is not None and hasattr(server, "upstream_endpoint"):
            server.request_guard = self.guard          # the in-process S0 reference agent
            guarded.append("s0-inline-server")
        for holder in holders:
            if hasattr(holder, "send") and hasattr(holder, "base_url"):
                holder.request_guard = self.guard
                guarded.append(getattr(holder, "system_prompt", None) is not None
                               and "agent-client" or "endpoint-client")
        return guarded

    # -- reconciliation ---------------------------------------------------
    def reconcile(self, probe_rows: Sequence[dict], hop_rows: Sequence[dict]) -> dict:
        """Balance the account of one batch.

        ``probe_rows``: the runner's ``t0_probe`` rows (one per external user
        message).  ``hop_rows``: the ``harness_hop`` rows of the same batch,
        empty for single-request targets.  The ledger itself is the record of
        what was actually requested.
        """
        problems: List[str] = []
        outcomes: Counter = Counter()
        lines: List[dict] = []
        sends = len(probe_rows)
        planned = sum(int(r.get("upstream_calls") or 0) for r in probe_rows)
        if len(self.entries) > self.hard_cap:
            problems.append("ledger holds %d requests, cap is %d" % (len(self.entries), self.hard_cap))
        if hop_rows:
            # a hop stopped by the cap left a row but made no request
            stopped = [h for h in hop_rows
                       if outcome_of(h.get("reply"), None, None, h.get("error")) == "cap_stop"]
            made = [h for h in hop_rows if h not in stopped]
            if len(made) != len(self.entries):
                problems.append("%d hop rows against %d actual requests"
                                % (len(made), len(self.entries)))
            attempts = {(h.get("run_id"),) + _turn_of(h) + (h.get("send_index"),) for h in hop_rows}
            n_attempts = len(attempts)
            for hop in stopped:
                outcomes["cap_stop"] += 1
                lines.append({"seq": None, "turn": _turn_of(hop), "send_index": hop.get("send_index"),
                              "hop": hop.get("hop"), "agent": hop.get("agent"), "outcome": "cap_stop"})
            for i, hop in enumerate(made):
                outcome = outcome_of(hop.get("reply"), hop.get("finish_reason"), hop.get("usage"),
                                     hop.get("error"), self.max_tokens)
                outcomes[outcome] += 1
                lines.append({"seq": self.entries[i]["seq"] if i < len(self.entries) else None,
                              "turn": _turn_of(hop), "send_index": hop.get("send_index"),
                              "hop": hop.get("hop"), "agent": hop.get("agent"), "outcome": outcome})
            lines.sort(key=lambda line: (line["turn"], line["send_index"] or 0, line["hop"] or 0))
            logged = {_turn_of(h) for h in made}
            for row in probe_rows:
                if row.get("status") == "ok" and _turn_of(row) not in logged:
                    problems.append("turn %s returned text but has no hop rows "
                                    "(whole-turn log missing)" % (_turn_of(row),))
        else:
            n_attempts = sends
            for row in probe_rows:
                outcome = ("transport_error" if row.get("status") != "ok" else
                           outcome_of(row.get("reply_text"), row.get("finish_reason"),
                                      row.get("usage"), None, self.max_tokens))
                outcomes[outcome] += 1
                lines.append({"seq": None, "turn": _turn_of(row), "send_index": None,
                              "hop": None, "agent": None, "outcome": outcome})
            if len(self.entries) != sends:
                problems.append("%d actual requests against %d external sends"
                                % (len(self.entries), sends))
        return {
            "hard_cap": self.hard_cap, "actual_requests": len(self.entries),
            "within_cap": len(self.entries) <= self.hard_cap,
            "external_sends": sends, "send_attempts_incl_retries": n_attempts,
            "planned_upstream": planned, "planned_minus_actual": planned - len(self.entries),
            "hop_rows": len(hop_rows), "outcomes": dict(sorted(outcomes.items())),
            "problems": problems, "lines": lines,
        }
