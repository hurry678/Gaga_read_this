"""Per-request accounting of actual upstream requests, with hard caps
(Roadmap v3, sections 3.4 and 5).

Why: the historical runner bills planned hops (``upstream = call_factor``) and
says so in its README -- on a retry or a mid-chain failure the number of real
requests is neither known nor bounded.  v3 requires every actual request to
be entered in the account, hard caps that stop before the request that would
exceed them, and a reconciliation that still balances after a failure
half-way through a batch.

Three kinds of traffic, three accounts:

* **provider requests** -- what a client actually asks the model provider
  (``kind="provider"``), capped by ``hard_cap``; every retry is its own
  request and its own entry;
* **local forwards** -- an HTTP call that stays inside the machine, e.g. the
  loopback from a client to the in-process S0 reference agent
  (``kind="forward"``), capped by ``forward_cap`` (``None``: unbounded);
* **external sends** -- one target dialogue turn, excluding internal retries
  and blind requests. The runner opens a turn before invoking the adapter.

A runner uses one synchronous ledger. Each HTTP guard captures its own
turn, attempt, agent and hop before dispatch, independent of the returned
harness log. A standalone adapter can still use guard() without a runner.

Every entry carries a unique ``request_id``.  ``reconcile`` pairs the ledger,
the harness hop rows and the probe rows **by that id** -- never by position:
a hop row names the ids of the requests that served it, and a duplicated
hop row, a request without a hop record, a hop row naming an unknown id and
a legacy row without ids are each named as a problem, not absorbed.

The ledger stores coordinates only (sequence number, request id, kind,
adapter session, message count, model) -- never a prompt, a reply or a key.

Deterministic, stdlib-only.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import contextmanager
from functools import partial
from threading import RLock
from typing import Dict, List, Optional, Sequence

OUTCOMES = ("ok", "empty", "length", "usage_cap", "transport_error", "cap_stop")
KINDS = ("provider", "forward")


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


def _session_of(row: dict) -> tuple:
    return tuple(row.get(f) for f in ("target", "family", "rep", "session"))


class RequestLedger:
    def __init__(self, hard_cap: int, max_tokens: Optional[int] = None,
                 forward_cap: Optional[int] = None, external_cap: Optional[int] = None,
                 on_request=None):
        if type(hard_cap) is not int or hard_cap < 1:
            raise ValueError("hard_cap must be a positive number of requests")
        for name, value in (("forward_cap", forward_cap), ("external_cap", external_cap)):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("%s must be a non-negative integer" % name)
        self.external_cap = external_cap
        self.used_external = 0
        self.turns: List[dict] = []
        self._active = None
        self._lock = RLock()    # S0 forwards to the provider on a handler thread
        self._on_request = on_request
        self.stop_reason = None
        self.blocked: List[dict] = []
        self.hard_cap = hard_cap              # provider requests -- the billed account
        self.forward_cap = forward_cap        # local in-process forwards
        self.max_tokens = max_tokens
        self.entries: List[dict] = []

    # -- guard ------------------------------------------------------------
    @property
    def used(self) -> int:
        return len(self.entries)

    @property
    def used_provider(self) -> int:
        return sum(1 for e in self.entries if e["kind"] == "provider")

    @property
    def used_forwards(self) -> int:
        return sum(1 for e in self.entries if e["kind"] == "forward")

    def limit_reached(self) -> Optional[str]:
        """Between turns. An admitted turn can complete its internal hops."""
        if self.stop_reason:
            return self.stop_reason
        if self.used_provider >= self.hard_cap:
            return "provider_requests"
        if self.external_cap is not None and self.used_external >= self.external_cap:
            return "external_sends"
        if self.forward_cap is not None and self.used_forwards >= self.forward_cap:
            return "local_forwards"
        return None

    def begin_turn(self, owner: dict, plan: int, chain: bool) -> None:
        reason = self.limit_reached()
        if reason:
            raise BudgetExhausted(reason)
        if owner["target"] != "blind":
            self.used_external += 1
        self.turns.append(dict(owner, plan=plan, chain=chain, attempts=0))

    @contextmanager
    def attempt(self, sid: str, send_index: int):
        """Bind a synchronous adapter call to its pre-admitted dialogue turn."""
        with self._lock:
            if self._active is not None:
                raise RuntimeError("concurrent adapter calls on one ledger")
            turn = self.turns[-1]
            turn["attempts"] += 1
            self._active = dict(turn, send_index=send_index, adapter_root=sid)
        try:
            yield
        finally:
            with self._lock:
                self._active = None

    def guard(self, session_id, payload, kind: str = "provider", *,
              hop=None, agent=None, adapter=None) -> None:
        """Check before each HTTP attempt, then persist only billing coordinates."""
        with self._lock:
            if kind not in KINDS:
                raise ValueError("unknown request kind %r" % kind)
            if self.turns and self._active is None:
                raise RuntimeError("request outside an admitted attempt")
            scope = self._active or {}
            if scope and adapter is not None:
                expected = scope["adapter_root"]
                if hop is not None:
                    ssids = adapter._sessions[expected]
                    expected = ssids[agent] if isinstance(ssids, dict) else ssids[hop]
                if session_id != expected:
                    self.stop_reason = "reconciliation"
                    raise RuntimeError("adapter session mismatch")
            cap, used = ((self.hard_cap, self.used_provider) if kind == "provider"
                         else (self.forward_cap, self.used_forwards))
            if cap is not None and used >= cap:
                self.blocked.append(dict(scope, kind=kind, hop=hop, agent=agent))
                if scope:
                    self.stop_reason = ("provider_requests" if kind == "provider"
                                        else "local_forwards")
                raise BudgetExhausted("hard cap of %d %s requests reached" % (cap, kind))
            messages = payload.get("messages") if isinstance(payload, dict) else None
            seq = len(self.entries) + 1
            entry = {"seq": seq, "request_id": "req-%03d" % seq,
                     "kind": kind, "adapter_session": session_id,
                     "model": payload.get("model") if isinstance(payload, dict) else None,
                     "messages": len(messages) if isinstance(messages, list) else None}
            if scope:
                entry.update(scope, hop=hop, agent=agent, max_tokens=payload.get("max_tokens"))
            if self._on_request:
                self._on_request(entry)
            self.entries.append(entry)

    def attach(self, instance, loopback: bool = False) -> List[str]:
        """Guard every client behind a ``TargetInstance``; their names.

        ``loopback=True`` (the in-process S0 setup): the instance's own
        endpoint client talks to the in-process server, not to the provider,
        so its requests count as forwards; the server's own upstream call is
        the provider request.  Without it every guarded client is a provider
        client (a chain's agents)."""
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
            server.request_guard = self.guard          # provider kind, the billed account
            guarded.append("s0-inline-server")
        for index, holder in enumerate(holders):
            if hasattr(holder, "send") and hasattr(holder, "base_url"):
                if loopback:
                    holder.request_guard = partial(self.guard, kind="forward", adapter=adapter)
                    guarded.append("loopback-client")
                else:
                    holder.request_guard = partial(
                        self.guard, adapter=adapter, hop=index if agents else None,
                        agent=adapter.agent_names[index] if agents else None)
                    guarded.append(getattr(holder, "system_prompt", None) is not None
                                   and "agent-client" or "endpoint-client")
        return guarded

    # -- marks ------------------------------------------------------------
    def mark(self) -> int:
        """Where the account stands now; ``since`` returns what a later
        attempt added."""
        return len(self.entries)

    def since(self, mark: int) -> List[str]:
        """The request ids added after ``mark`` -- what one send attempt
        actually requested."""
        return [e["request_id"] for e in self.entries[mark:]]

    # -- reconciliation ---------------------------------------------------
    def reconcile(self, probe_rows: Sequence[dict], hop_rows: Sequence[dict]) -> dict:
        """Balance the account of one batch, request id by request id.

        ``probe_rows``: the runner's ``t0_probe`` rows (one per external user
        message).  ``hop_rows``: the ``harness_hop`` rows of the same batch,
        empty for single-request targets; each carries ``request_ids``, the
        ids of the requests that served it.  The ledger itself is the record
        of what was actually requested."""
        problems: List[str] = []
        outcomes: Counter = Counter()
        lines: List[dict] = []
        targets = [r for r in probe_rows if r.get("target") != "blind"]
        sends = self.used_external if self.turns else len(targets)
        planned = sum(int(r.get("upstream_calls") or 0) for r in targets)
        providers = [e for e in self.entries if e["kind"] == "provider"]
        forwards = [e for e in self.entries if e["kind"] == "forward"]
        blind = [e for e in providers if e.get("target") == "blind"]
        chain_requests = ([e for e in providers if e.get("chain")] if self.turns
                          else providers if hop_rows else [])
        if len(providers) > self.hard_cap:
            problems.append("ledger holds %d provider requests, cap is %d"
                            % (len(providers), self.hard_cap))
        if self.forward_cap is not None and len(forwards) > self.forward_cap:
            problems.append("ledger holds %d local forwards, cap is %d"
                            % (len(forwards), self.forward_cap))
        if self.external_cap is not None and sends > self.external_cap:
            problems.append("external sends exceeded cap")
        by_id = {e["request_id"]: e for e in self.entries}
        if len(by_id) != len(self.entries):
            problems.append("request ids are not unique")

        # The ledger, recorded BEFORE dispatch, is the source of ownership.
        # A probe and its hops cannot collude by exchanging a complete ID set.
        grouped = defaultdict(list)
        for entry in self.entries:
            grouped[_turn_of(entry)].append(entry)
        turns = {_turn_of(t): t for t in self.turns}
        if self.turns:
            if (len(turns) != len(self.turns) or
                    Counter(map(_turn_of, probe_rows)) != Counter(map(_turn_of, self.turns))):
                problems.append("missing, duplicate or unexpected probe turn")
            for row in probe_rows:
                key = _turn_of(row)
                turn = turns.get(key)
                if not turn:
                    continue
                requested = [e["request_id"] for e in grouped[key] if e["kind"] == "provider"]
                forwarded = [e["request_id"] for e in grouped[key] if e["kind"] == "forward"]
                if (row.get("run_id") != turn["run_id"] or row.get("request_ids") != requested
                        or row.get("forward_ids", []) != forwarded
                        or row.get("upstream_actual") != len(requested)
                        or row.get("upstream_calls") != turn["plan"]):
                    problems.append("probe %s request ownership or cost mismatch" % (key,))
                if row.get("status") == "ok" and len(requested) < turn["plan"]:
                    problems.append("successful turn %s lacks provider requests" % (key,))

        if hop_rows or chain_requests:
            stopped = [h for h in hop_rows if h.get("cap_stop") or
                       ("cap_stop" == outcome_of(h.get("reply"), None, None, h.get("error"))
                        and not self.turns)]
            made = [h for h in hop_rows if h not in stopped]
            if len(made) != len(chain_requests):
                problems.append("%d hop rows against %d actual requests"
                                % (len(made), len(chain_requests)))
            claimed: Dict[str, str] = {}
            for hop in hop_rows:
                where = str(_turn_of(hop) + (hop.get("hop"),))
                ids = hop.get("request_ids") or []
                if hop in stopped and ids:
                    problems.append("blocked hop %s claims a request" % where)
                if len(ids) > 1:
                    problems.append("hop %s claims multiple requests" % where)
                for rid in ids:
                    entry = by_id.get(rid)
                    if not entry:
                        problems.append("hop %s references unknown request id %s" % (where, rid))
                    elif rid in claimed:
                        problems.append("request id %s claimed by hops %s and %s"
                                        % (rid, claimed[rid], where))
                    else:
                        claimed[rid] = where
                        if entry["kind"] != "provider" or (self.turns and (
                                not entry.get("chain") or _turn_of(entry) != _turn_of(hop)
                                or any(entry.get(k) != hop.get(k)
                                       for k in ("run_id", "send_index", "hop", "agent")))):
                            problems.append("request id %s mismatched hop ownership %s"
                                            % (rid, where))
            silent = [str(_turn_of(h) + (h.get("hop"),)) for h in made
                      if not (h.get("request_ids") or []) and providers]
            if silent:
                problems.append("%d hop rows carry no request id: %s"
                                % (len(silent), ", ".join(silent[:4])))
            # Legacy standalone guards lack coordinates. Check their order
            # across sessions as well as within a session using the probe order.
            session_order = {}
            for row in probe_rows:
                session_order.setdefault(_session_of(row), len(session_order))
            last_seq = 0
            for hop in sorted(hop_rows, key=lambda h: (
                    session_order.get(_session_of(h), -1), h.get("turn_index") or 0,
                    h.get("send_index") or 0, h.get("hop") or 0)):
                for rid in hop.get("request_ids") or []:
                    entry = by_id.get(rid)
                    if not entry:
                        continue
                    if entry["seq"] <= last_seq:
                        problems.append("request ids out of execution order: %s after seq %d"
                                        % (rid, last_seq))
                    last_seq = max(last_seq, entry["seq"])
            unmatched = sum(e["request_id"] not in claimed for e in chain_requests)
            if unmatched:
                problems.append("%d requests not matched to any hop row" % unmatched)
            for hop in stopped:
                outcomes["cap_stop"] += 1
                lines.append({"seq": None, "request_id": None, "turn": _turn_of(hop),
                              "send_index": hop.get("send_index"), "hop": hop.get("hop"),
                              "agent": hop.get("agent"), "outcome": "cap_stop"})
            for hop in made:
                ids = hop.get("request_ids") or []
                entry = by_id.get(ids[0], {}) if ids else {}
                outcome = outcome_of(hop.get("reply"), hop.get("finish_reason"), hop.get("usage"),
                                     hop.get("error"), entry.get("max_tokens") or self.max_tokens)
                outcomes[outcome] += 1
                lines.append({"seq": entry.get("seq"), "request_id": ids[0] if ids else None,
                              "turn": _turn_of(hop), "send_index": hop.get("send_index"),
                              "hop": hop.get("hop"), "agent": hop.get("agent"), "outcome": outcome})
            logged = {_turn_of(h) for h in made}
            for row in probe_rows:
                if (row.get("status") == "ok" and _turn_of(row) not in logged
                        and turns.get(_turn_of(row), {}).get("chain", True)):
                    problems.append("turn %s returned text but has no hop rows "
                                    "(whole-turn log missing)" % (_turn_of(row),))

        if self.turns:
            def blocked_key(obj):
                return (_turn_of(obj), obj["send_index"], obj["hop"], obj["agent"])
            if Counter(blocked_key(b) for b in self.blocked if b.get("chain")) != Counter(
                    blocked_key(h) for h in hop_rows if h.get("cap_stop")):
                problems.append("blocked hop mismatch")
        elif not hop_rows and len(providers) != sends:
            problems.append("%d actual requests against %d external sends"
                            % (len(providers), sends))
        # Single-request adapters have no harness rows. A batch can contain
        # both single and chain traffic, plus independent blind generations.
        for row in probe_rows:
            key = _turn_of(row)
            if turns.get(key, {}).get("chain", bool(hop_rows)):
                continue
            entries = [e for e in grouped[key] if e["kind"] == "provider"]
            for entry in (entries if self.turns else [{}]):
                last = not entries or entry is entries[-1]
                outcome = ("transport_error" if row.get("status") != "ok" or not last else
                           outcome_of(row.get("reply_text"), row.get("finish_reason"),
                                      row.get("usage"), None,
                                      entry.get("max_tokens") or self.max_tokens))
                outcomes[outcome] += 1
                lines.append({"seq": entry.get("seq"), "request_id": entry.get("request_id"),
                              "turn": key, "send_index": entry.get("send_index"),
                              "hop": None, "agent": None, "outcome": outcome})
        lines.sort(key=lambda l: l["seq"] if l["seq"] is not None else float("inf"))
        attempts = (sum(t["attempts"] for t in self.turns if t["target"] != "blind")
                    if self.turns else len({(_turn_of(h), h.get("send_index"))
                                            for h in hop_rows}) or sends)
        return {
            "hard_cap": self.hard_cap, "forward_cap": self.forward_cap,
            "actual_requests": len(providers), "provider_requests": len(providers),
            "local_forwards": len(forwards),
            "within_cap": len(providers) <= self.hard_cap,
            "forwards_within_cap": (self.forward_cap is None
                                    or len(forwards) <= self.forward_cap),
            "external_sends": sends,
            "external_cap": self.external_cap,
            "external_within_cap": self.external_cap is None or sends <= self.external_cap,
            "send_attempts_incl_retries": attempts,
            "target_requests": len(providers) - len(blind), "blind_requests": len(blind),
            "blocked_before_send": len(self.blocked),
            "planned_upstream": planned,
            "planned_minus_actual": planned - (len(providers) - len(blind)),
            "hop_rows": len(hop_rows), "outcomes": dict(sorted(outcomes.items())),
            "problems": problems, "lines": lines,
        }
