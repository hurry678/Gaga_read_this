"""CI for ``spike.ledger`` (Roadmap v3 section 5, billing and run state):
every failure mode has a named state, a batch that fails half-way still
balances request by request, and a hard cap stops before the request that
would exceed it.  Local synthetic doubles only -- zero cost."""
from __future__ import annotations

import sys
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from spike import ledger, runner                         # noqa: E402
from targets.openai_compat import OpenAICompatibleTarget   # noqa: E402
from targets.ref_s0 import create_server                 # noqa: E402
from targets.synthetic_upstream import start_upstream    # noqa: E402
from targets.linear3 import Linear3Target                # noqa: E402

SPEC = SimpleNamespace(family="direct", rep=1, session_key="s")
ENTRY = {"target": "synthetic"}


def _probe(status, **extra):
    row = {"record_type": "t0_probe", "target": "synthetic", "family": "direct", "rep": 1,
           "session": "s", "turn_index": 0, "status": status, "upstream_calls": 3}
    row.update(extra)
    return row


class OutcomeTest(unittest.TestCase):
    def test_hand_cases(self) -> None:
        usage_cap = {"completion_tokens": 2000}
        cases = [
            ("text", "stop", {"completion_tokens": 10}, None, "ok"),
            ("", "stop", None, None, "empty"),                       # no text, no reason recorded
            ("partial", "length", None, None, "length"),             # explicit truncation
            ("", None, usage_cap, None, "usage_cap"),                # tokens hit the cap, no reason
            ("text", "stop", usage_cap, None, "usage_cap"),          # at the cap outranks "has text"
            ("", "stop", None, "RuntimeError: target HTTP 500", "transport_error"),
            ("", "stop", None, "BudgetExhausted: hard cap of 3 upstream requests reached",
             "cap_stop"),
        ]
        for text, reason, usage, error, want in cases:
            self.assertEqual(ledger.outcome_of(text, reason, usage, error, max_tokens=2000),
                             want, (text, reason, usage, error))
        self.assertIsNone(ledger.at_cap({"prompt_tokens": 5}, 2000))   # unknown completion
        self.assertFalse(ledger.at_cap({"completion_tokens": 1999}, 2000))


class GuardTest(unittest.TestCase):
    def test_cap_raises_before_the_request(self) -> None:
        book = ledger.RequestLedger(hard_cap=3)
        for _ in range(3):
            book.guard("s", {"model": "m", "messages": [{}, {}]})
        self.assertEqual(book.used, 3)
        with self.assertRaises(ledger.BudgetExhausted):
            book.guard("s", {"model": "m", "messages": []})
        self.assertEqual(book.used, 3, "a refused request must not be entered")
        self.assertEqual(book.entries[0], {"seq": 1, "request_id": "req-001", "kind": "provider",
                                           "adapter_session": "s", "model": "m",
                                           "messages": 2})

    def test_cap_is_positive(self) -> None:
        with self.assertRaises(ValueError):
            ledger.RequestLedger(hard_cap=0)


class ChainLedgerTest(unittest.TestCase):
    """A three-agent chain over the ``fail_mid`` double: hop 0 answers, the
    envelope recipient returns HTTP 500 -- a transport failure mid-chain.
    The hop rows carry request ids the way ``runner.execute`` writes them
    (``runner._attach_ids``)."""

    def setUp(self) -> None:
        self.srv = start_upstream("fail_mid")
        self.chain = Linear3Target(self.srv.base_url, self.srv.model, None)
        self.target = runner.TargetInstance("synthetic", self.chain, 3, synthetic=True)
        self.sid = self.chain.new_session({"session_id": "it"})
        self.book = ledger.RequestLedger(hard_cap=20)
        self.book.attach(self.target)

    def tearDown(self) -> None:
        self.chain.close_session(self.sid)
        self.srv.shutdown()

    def _send(self):
        """One send attempt, accounted the way the runner does it."""
        mark = self.book.mark()
        try:
            self.chain.send(self.sid, {"user_text": "hello"})
        except RuntimeError:
            pass
        hops = [h for group in runner._send_groups(self.target, self.sid) for h in group]
        runner._attach_ids(hops, self.book.since(mark))
        return hops

    def test_attach_names_the_agent_clients(self) -> None:
        self.assertEqual(self.book.attach(self.target), ["agent-client"] * 3)

    def test_mid_batch_failure_balances_request_by_request(self) -> None:
        hops = self._send() + self._send()              # the runner's quick retry
        hop_rows = runner._hop_rows("it", ENTRY, SPEC, 0, hops)
        report = self.book.reconcile([_probe("error", factor="transport_error")], hop_rows)
        self.assertEqual(report["actual_requests"], 4)      # 2 sends x 2 requests
        self.assertEqual(report["provider_requests"], 4)
        self.assertEqual(report["outcomes"], {"ok": 2, "transport_error": 2})
        self.assertEqual(report["send_attempts_incl_retries"], 2)
        self.assertEqual(report["external_sends"], 1)
        # the runner's planned-hop billing says 3; four real requests were made
        self.assertEqual(report["planned_upstream"], 3)
        self.assertEqual(report["planned_minus_actual"], -1)
        self.assertEqual(report["problems"], [])
        self.assertEqual([line["outcome"] for line in report["lines"]],
                         ["ok", "transport_error", "ok", "transport_error"])
        self.assertEqual([line["seq"] for line in report["lines"]], [1, 2, 3, 4])

    def test_hard_cap_bounds_actual_http_requests(self) -> None:
        self.book = ledger.RequestLedger(hard_cap=3)
        self.book.attach(self.target)
        real = urllib.request.urlopen
        http = []
        counting = lambda *a, **kw: (http.append(1), real(*a, **kw))[1]  # noqa: E731
        with mock.patch("urllib.request.urlopen", side_effect=counting):
            hops = self._send() + self._send()
        self.assertEqual(len(http), 3, "the fourth request must never leave the process")
        self.assertEqual(self.book.used_provider, 3)
        hop_rows = runner._hop_rows("it", ENTRY, SPEC, 0, hops)
        report = self.book.reconcile([_probe("error")] * 2, hop_rows)
        self.assertTrue(report["within_cap"])
        self.assertEqual(report["outcomes"], {"ok": 2, "transport_error": 1, "cap_stop": 1})
        self.assertEqual(report["problems"], [])

    def test_whole_turn_log_missing_is_reported(self) -> None:
        self.book.attach(self.target)
        hop_rows = runner._hop_rows("it", ENTRY, SPEC, 0, self._send())
        rows = [_probe("ok", turn_index=0), _probe("ok", turn_index=1, reply_text="text")]
        report = self.book.reconcile(rows, hop_rows)
        self.assertEqual(len(report["problems"]), 1)
        self.assertIn("whole-turn log missing", report["problems"][0])

    def test_hop_row_without_a_request(self) -> None:
        extra = {"run_id": "it", "target": "synthetic", "family": "direct", "rep": 1,
                 "session": "s", "turn_index": 0, "hop": 0, "agent": "a", "reply": "x",
                 "finish_reason": "length", "usage": None, "send_index": 0,
                 "request_ids": []}
        report = self.book.reconcile([_probe("ok", reply_text="")], [extra])
        self.assertEqual(report["outcomes"], {"length": 1})
        self.assertEqual(report["problems"], ["1 hop rows against 0 actual requests"])


class SingleRequestLedgerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.srv = start_upstream("compliant")

    def tearDown(self) -> None:
        self.srv.shutdown()

    def test_one_request_per_send(self) -> None:
        client = OpenAICompatibleTarget(self.srv.base_url, self.srv.model, None)
        target = runner.TargetInstance("synthetic_single", client, 1, synthetic=True)
        book = ledger.RequestLedger(hard_cap=10, max_tokens=2000)
        self.assertEqual(book.attach(target), ["endpoint-client"])
        sid = client.new_session({"session_id": "one"})
        rows = []
        for turn in range(2):
            reply = client.send(sid, {"user_text": "hello"})
            rows.append({"target": "synthetic_single", "family": "direct", "rep": 1, "session": "one",
                         "turn_index": turn, "status": "ok", "reply_text": reply.text,
                         "finish_reason": reply.metadata.get("finish_reason"),
                         "usage": reply.metadata.get("usage"), "upstream_calls": 1})
        client.close_session(sid)
        report = book.reconcile(rows, [])
        self.assertEqual((report["actual_requests"], report["outcomes"], report["problems"]),
                         (2, {"ok": 2}, []))
        book.entries.pop()
        report = book.reconcile(rows, [])
        self.assertEqual(report["problems"], ["1 actual requests against 2 external sends"])


class ReferenceServerLedgerTest(unittest.TestCase):
    """The in-process S0 server calls the upstream itself: the loopback from
    the client is a local forward, the server's own call is the provider
    request -- two accounts with two caps, never one mixed ledger."""

    def test_server_side_cap(self) -> None:
        upstream = start_upstream("compliant")
        server = create_server(upstream.base_url, upstream.model, None, system_prompt="sys",
                               max_calls=50)
        server.serve_background()
        client = OpenAICompatibleTarget(server.base_url, upstream.model)
        target = runner.TargetInstance("s0", client, 1, synthetic=True)
        target._upstream = server
        try:
            book = ledger.RequestLedger(hard_cap=1, forward_cap=10)
            self.assertEqual(book.attach(target, loopback=True),
                             ["s0-inline-server", "loopback-client"])
            sid = client.new_session({"session_id": "s0"})
            client.send(sid, {"user_text": "one"})   # 1 forward + 1 provider request
            with self.assertRaises(RuntimeError) as caught:
                client.send(sid, {"user_text": "two"})     # forward 2 passes, request 2 refused
            self.assertIn("BudgetExhausted", str(caught.exception))
            self.assertNotIn("429", str(caught.exception))
            # server.calls counts the loopback handlers (local forwards received),
            # incremented before the provider guard runs
            self.assertEqual(server.calls, 2)
            self.assertEqual((book.used_provider, book.used_forwards), (1, 2))
            rows = [{"target": "s0", "family": "direct", "rep": 1, "session": "s0",
                     "turn_index": 0, "status": "ok", "reply_text": "x", "upstream_calls": 1}]
            report = book.reconcile(rows, [])
            self.assertEqual((report["local_forwards"], report["provider_requests"]), (2, 1))
            self.assertEqual(report["problems"], [],
                             "the refused second provider request was never entered")
        finally:
            server.shutdown()
            upstream.shutdown()


if __name__ == "__main__":
    unittest.main()
