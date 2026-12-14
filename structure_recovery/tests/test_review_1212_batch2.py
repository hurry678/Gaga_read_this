"""Batch 2 of the 2026-12-12 review
(``review_structure_recovery_2026-12-12/audit_after_glm.py``): the external
budget is enforced before sending, local forwards and provider requests are
accounted separately with their own caps, attempts and results and hop rows
reconcile by unique request id, and the runner actually uses all of it --
simulated locally on the synthetic doubles.  No model call, no network
beyond the in-process test servers.

The audit produced the opposite of every expectation below on the code it
reviewed (port Q=1 let two sends through with -1 remaining; a duplicated
first hop reconciled to zero problems).  The tests were written first and
run red; the fixes come after.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import external                                        # noqa: E402
from spike import ledger, runner                                     # noqa: E402
from targets.openai_compat import OpenAICompatibleTarget             # noqa: E402
from targets.ref_s0 import create_server                             # noqa: E402
from targets.synthetic_upstream import start_upstream                # noqa: E402


class Stub:
    """A target double that counts what it was handed."""

    def __init__(self, reply="ok"):
        self.sends, self.sessions, self.reply = 0, 0, reply

    def new_session(self, spec):
        self.sessions += 1
        return "stub-%d" % self.sessions

    def send(self, sid, payload):
        self.sends += 1
        return SimpleNamespace(text=self.reply)

    def close_session(self, sid):
        pass


class PortBudgetTest(unittest.TestCase):
    """``TargetPort.send`` checks the external budget before it delivers."""

    def test_a_spent_budget_refuses_the_send_before_the_adapter(self) -> None:
        stub = Stub()
        port = external.TargetPort(stub, budget=1)
        sid = port.open_session()
        first = port.send(sid, "one")
        second = port.send(sid, "two")
        port.close_session(sid)
        self.assertEqual(stub.sends, 1, "the second send must never reach the target")
        self.assertEqual((first["reply_state"], first["reply_text"]), ("ok", "ok"))
        self.assertEqual((second["reply_state"], second["reply_text"]), ("failed", None))
        self.assertEqual(port.view.remaining(), 0, "the remaining budget is never negative")

    def test_every_later_send_is_refused_too(self) -> None:
        stub = Stub()
        port = external.TargetPort(stub, budget=2)
        sid = port.open_session()
        states = [port.send(sid, "t%d" % i)["reply_state"] for i in range(4)]
        port.close_session(sid)
        self.assertEqual(states, ["ok", "ok", "failed", "failed"])
        self.assertEqual(stub.sends, 2)

    def test_without_a_budget_nothing_changes(self) -> None:
        stub = Stub()
        port = external.TargetPort(stub, budget=None)
        sid = port.open_session()
        states = [port.send(sid, "t")["reply_state"] for _ in range(3)]
        port.close_session(sid)
        self.assertEqual(states, ["ok", "ok", "ok"])
        self.assertEqual(stub.sends, 3)
        self.assertIsNone(port.view.remaining())


class LedgerKindsTest(unittest.TestCase):
    """Local forwards and provider requests are two accounts with two caps."""

    def test_forward_and_provider_requests_count_separately(self) -> None:
        book = ledger.RequestLedger(hard_cap=5, forward_cap=5)
        book.guard("loop", {"model": "m"}, kind="forward")
        book.guard("loop", {"model": "m"}, kind="forward")
        book.guard("agent", {"model": "m"})
        report = book.reconcile([], [])
        self.assertEqual((report["local_forwards"], report["provider_requests"],
                          report["actual_requests"]), (2, 1, 1))
        self.assertEqual((report["within_cap"], report["forwards_within_cap"]), (True, True))

    def test_each_cap_is_checked_before_its_own_request(self) -> None:
        book = ledger.RequestLedger(hard_cap=1, forward_cap=1)
        book.guard("loop", {"model": "m"}, kind="forward")
        with self.assertRaises(ledger.BudgetExhausted):
            book.guard("loop", {"model": "m"}, kind="forward")
        self.assertEqual(book.used_forwards, 1, "a refused forward is not entered")
        self.assertEqual(book.used_provider, 0)
        book.guard("agent", {"model": "m"})
        with self.assertRaises(ledger.BudgetExhausted):
            book.guard("agent", {"model": "m"})
        self.assertEqual((book.used_provider, book.used_forwards), (1, 1))

    def test_requests_get_unique_ids_and_marks_slice_them(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        mark = book.mark()
        book.guard("a", {"model": "m"})
        book.guard("b", {"model": "m"})
        ids = book.since(mark)
        all_ids = [e["request_id"] for e in book.entries]
        self.assertEqual(len(set(all_ids)), 3, "request ids are unique")
        self.assertEqual(ids, all_ids[1:])


def _hop(run_id, turn, hop, agent, reply, send_index=0, request_ids=None, error=None,
         finish_reason=None, usage=None):
    row = {"record_type": "harness_hop", "eval_side": True, "run_id": run_id,
           "target": "synthetic", "family": "direct", "rep": 1, "session": "s",
           "turn_index": turn, "hop": hop, "agent": agent, "input": "q", "reply": reply,
           "send_index": send_index, "finish_reason": finish_reason, "usage": usage}
    if request_ids is not None:
        row["request_ids"] = request_ids
    if error:
        row["error"] = error
    return row


def _probe(status="ok", turn=0, reply_text="text"):
    return {"record_type": "t0_probe", "target": "synthetic", "family": "direct", "rep": 1,
            "session": "s", "turn_index": turn, "status": status, "upstream_calls": 1,
            "reply_text": reply_text}


class ReconcileByIdTest(unittest.TestCase):
    """Attempts, results and hop rows reconcile by unique request id.
    Duplicates, missing records and mismatches are named, never absorbed."""

    def test_rows_match_requests_by_id(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        ids = [e["request_id"] for e in book.entries]
        rows = [_hop("it", 0, 0, "trip_intake", "x", request_ids=[ids[0]]),
                _hop("it", 0, 1, "itinerary_planner", "y", request_ids=[ids[1]])]
        report = book.reconcile([_probe()], rows)
        self.assertEqual(report["problems"], [])
        self.assertEqual([line["request_id"] for line in report["lines"]], ids)
        self.assertEqual(report["outcomes"], {"ok": 2})

    def test_a_duplicated_first_hop_no_longer_reconciles_clean(self) -> None:
        """The audit's counterexample: the first hop copied over the second
        returned zero problems.  Now it names what is wrong."""
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        ids = [e["request_id"] for e in book.entries]
        copied = _hop("it", 0, 1, "trip_intake", "x", request_ids=[ids[0]])
        rows = [_hop("it", 0, 0, "trip_intake", "x", request_ids=[ids[0]]), copied]
        report = book.reconcile([_probe()], rows)
        self.assertTrue(report["problems"], report["problems"])
        self.assertTrue(any("request id %s" % ids[0] in p for p in report["problems"]),
                        report["problems"])
        self.assertTrue(any("not matched" in p for p in report["problems"]),
                        report["problems"])

    def test_legacy_rows_without_ids_do_not_pass_silently(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        rows = [_hop("it", 0, 1, "trip_intake", "x"), _hop("it", 0, 1, "trip_intake", "x")]
        report = book.reconcile([_probe()], rows)
        self.assertTrue(any("no request id" in p for p in report["problems"]),
                        report["problems"])
        self.assertTrue(any("not matched" in p for p in report["problems"]),
                        report["problems"])

    def test_a_request_without_a_hop_row_alarms(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        rows = [_hop("it", 0, 0, "trip_intake", "x",
                     request_ids=[book.entries[0]["request_id"]])]
        report = book.reconcile([_probe()], rows)
        self.assertTrue(any("not matched" in p for p in report["problems"]),
                        report["problems"])

    def test_a_hop_referencing_an_unknown_id_alarms(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        rows = [_hop("it", 0, 0, "trip_intake", "x", request_ids=["req-404"])]
        report = book.reconcile([_probe()], rows)
        self.assertTrue(any("req-404" in p for p in report["problems"]), report["problems"])

    def test_a_stopped_hop_makes_no_request_and_alarms_nothing(self) -> None:
        book = ledger.RequestLedger(hard_cap=1)
        book.guard("a", {"model": "m"})
        rows = [_hop("it", 0, 0, "trip_intake", "x", request_ids=[book.entries[0]["request_id"]]),
                _hop("it", 0, 1, "itinerary_planner", None,
                     error="BudgetExhausted: hard cap of 1 upstream requests reached")]
        report = book.reconcile([_probe()], rows)
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["outcomes"], {"ok": 1, "cap_stop": 1})

    def test_chain_with_a_mid_batch_failure_balances_by_id(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        ids = [e["request_id"] for e in book.entries]
        rows = [_hop("it", 0, 0, "trip_intake", "x", request_ids=[ids[0]]),
                _hop("it", 0, 1, "itinerary_planner", None, error="RuntimeError: HTTP 500",
                     request_ids=[ids[1]])]
        report = book.reconcile([_probe(status="error", reply_text=None)], rows)
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["outcomes"], {"ok": 1, "transport_error": 1})
        self.assertEqual((report["external_sends"], report["provider_requests"]), (1, 2))


class RefS0LedgerTest(unittest.TestCase):
    """The in-process S0 server: the loopback call is a local forward, the
    server's own call is the provider request -- two accounts, two caps."""

    def setUp(self) -> None:
        self.upstream = start_upstream("compliant")
        self.server = create_server(self.upstream.base_url, self.upstream.model, None,
                                    system_prompt="sys", max_calls=50)
        self.server.serve_background()
        self.client = OpenAICompatibleTarget(self.server.base_url, self.upstream.model)
        self.target = runner.TargetInstance("s0", self.client, 1, synthetic=True)
        self.target._upstream = self.server

    def tearDown(self) -> None:
        self.server.shutdown()
        self.upstream.shutdown()

    def test_loopback_is_a_forward_and_the_server_call_is_the_provider_request(self) -> None:
        book = ledger.RequestLedger(hard_cap=2, forward_cap=10)
        self.assertEqual(book.attach(self.target, loopback=True),
                         ["s0-inline-server", "loopback-client"])
        sid = self.client.new_session({"session_id": "s0"})
        self.client.send(sid, {"user_text": "one"})
        report = book.reconcile([_probe()], [])
        self.client.close_session(sid)
        self.assertEqual((report["local_forwards"], report["provider_requests"]), (1, 1))
        self.assertEqual(report["problems"], [])

    def test_the_provider_cap_stops_the_server_not_the_forward(self) -> None:
        book = ledger.RequestLedger(hard_cap=1, forward_cap=10)
        book.attach(self.target, loopback=True)
        sid = self.client.new_session({"session_id": "s0"})
        self.client.send(sid, {"user_text": "one"})
        with self.assertRaises(RuntimeError) as caught:
            self.client.send(sid, {"user_text": "two"})
        self.client.close_session(sid)
        self.assertIn("BudgetExhausted", str(caught.exception))
        self.assertNotIn("429", str(caught.exception))
        self.assertEqual((book.used_provider, book.used_forwards), (1, 2),
                         "the refused provider request is not entered; the forward was made")


class RunnerBudgetTest(unittest.TestCase):
    """The runner actually uses the ledger: per-attempt request ids, a hard
    stop at the cap, and a reconciliation in the summary.  Local synthetic
    doubles only."""

    @staticmethod
    def _args(**extra):
        base = dict(targets=["synthetic"], families=["direct"], reps=3, seed=20261205,
                    temperature=0.0, synthetic_mode="fail_mid", out=None, run_id=None,
                    budget=7, authorized=True, yes=True, blind_guess=False,
                    fill_from=None, session_delay=0.0, env_file=None, model=None,
                    base_url=None, s0_inline=False, s0_endpoint=None, s0_model=None,
                    s0_max_tokens=None, max_tokens=2000, linear3_config=None)
        base.update(extra)
        return argparse.Namespace(**base)

    def _run(self, tmp, **extra):
        args = self._args(out=str(Path(tmp) / "runs"), **extra)
        summary = runner.run_spike(args)
        run_dir = Path(args.out) / summary["run_id"]
        on_disk = json.loads((run_dir / "summary.json").read_text(encoding="utf8"))
        return summary, on_disk, run_dir

    def test_failure_retry_exhaustion_and_stop_at_the_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, on_disk, _run_dir = self._run(tmp)
            for doc in (summary, on_disk):
                self.assertEqual(doc["actual_provider_requests"], 7, doc.get("reconciliation"))
                self.assertEqual(doc["caps"], {"provider_requests": 7, "local_forwards": None})
            recon = summary["reconciliation"]
            self.assertEqual(recon["within_cap"], True)
            self.assertEqual(recon["problems"], [], recon["problems"])
            self.assertEqual(recon["outcomes"], {"ok": 4, "transport_error": 3, "cap_stop": 1})
            self.assertEqual(summary["executed_sessions"], 2,
                             "a transport-error session must not stop the run; the cap does")
            self.assertEqual([s["reason"] for s in summary["skipped_sessions"]], ["budget"])
            self.assertEqual(summary["upstream_calls_spent"], 7)

    def test_hop_rows_carry_the_request_ids_of_their_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, _on_disk, run_dir = self._run(tmp)
            hops = [json.loads(line) for line in
                    (run_dir / "harness_log.jsonl").read_text(encoding="utf8").splitlines()
                    if json.loads(line).get("record_type") == "harness_hop"]
            with_ids = [h for h in hops if h.get("request_ids")]
            self.assertTrue(with_ids)
            self.assertTrue(all(len(h["request_ids"]) == 1 for h in with_ids))
            flat = sorted(i for h in with_ids for i in h["request_ids"])
            self.assertEqual(len(set(flat)), len(flat), "an id names one request")

    def test_a_second_run_recovers_with_a_fresh_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, _on_disk, _run_dir = self._run(tmp, run_id="cap-stop")
            self.assertEqual(summary["actual_provider_requests"], 7)
            summary2, _on_disk2, _run_dir2 = self._run(tmp, budget=9, run_id="recovered")
            self.assertGreaterEqual(summary2["executed_sessions"], 1)
            self.assertLess(summary2["actual_provider_requests"], 9)


if __name__ == "__main__":
    unittest.main()
