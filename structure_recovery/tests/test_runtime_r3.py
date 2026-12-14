"""R3 accounting regression. Only loopback HTTP doubles, no service credentials."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from spike import ledger, runner
from targets.mas_dag import MasDagTarget
from targets.synthetic_upstream import start_upstream


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="r3-runtime-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.server = start_upstream("compliant")
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        env = self.tmp / "local.env"
        env.write_text("base_url=%s\napi_key=fixture-key\nmodel=fixture\n" %
                       self.server.base_url, encoding="utf8")
        self.args = argparse.Namespace(
            env_file=str(env), model=None, base_url=None, max_tokens=2000,
            linear3_config=None, targets=["s1_star_3"], s0_endpoint=None,
            s0_model=None, s0_inline=False, s0_max_tokens=None, families=["direct"],
            reps=2, budget=30, seed=42, temperature=0.0, synthetic_mode="compliant",
            out=str(self.tmp), run_id="run", authorized=True, yes=True,
            blind_guess=False, fill_from=None, session_delay=0.0, retry_attempts=1)
        self.http = []
        urlopen = urllib.request.urlopen

        def loopback_only(req, *args, **kwargs):
            if not req.host.startswith("127.0.0.1:"):
                raise AssertionError("non-local request")
            payload = json.loads(req.data)
            self.http.append((req.host, len(payload["messages"])))
            return urlopen(req, *args, **kwargs)

        patch = mock.patch("urllib.request.urlopen", side_effect=loopback_only)
        patch.start()
        self.addCleanup(patch.stop)

    def run_case(self, **kwargs):
        vars(self.args).update(kwargs)
        summary = runner.run_spike(self.args)
        folder = self.tmp / self.args.run_id

        def read(name, kind=None):
            rows = [json.loads(line) for line in (folder / name).read_text().splitlines()]
            return [r for r in rows if kind is None or r["record_type"] == kind]

        self.probes = read("transcripts.jsonl", "t0_probe")
        self.hops = read("harness_log.jsonl", "harness_hop")
        self.assertEqual(summary["reconciliation"]["problems"], [])
        self.assertEqual(len(self.http), summary["actual_provider_requests"] +
                         summary["local_forwards"])
        return summary

    def test_q_stops_inside_multiturn_before_any_more_calls(self):
        summary = self.run_case(families=["multi_turn_drill"], external_cap=2,
                                blind_guess=True)
        self.assertEqual(len(self.http), 6)
        self.assertEqual(summary["caps"]["external_sends"], 2)
        self.assertEqual(summary["reconciliation"]["external_sends"], 2)
        self.assertEqual(summary["reconciliation"]["planned_upstream"], 6)
        self.assertEqual(summary["planned_upstream_calls"], 24)
        self.assertEqual([p["upstream_calls"] for p in self.probes], [3, 3])
        self.assertEqual(summary["stop_reason"], "external_sends")

    def test_zero_q_sends_and_charges_nothing(self):
        summary = self.run_case(external_cap=0)
        self.assertEqual((len(self.http), len(self.probes)), (0, 0))
        self.assertEqual(summary["reconciliation"]["external_sends"], 0)

    def test_forward_cap_stops_inline_and_later_baseline(self):
        summary = self.run_case(targets=["s0"], s0_inline=True, forward_cap=1,
                                blind_guess=True)
        self.assertEqual((summary["local_forwards"], len(self.http)), (1, 2))
        self.assertEqual(summary["caps"]["local_forwards"], 1)
        self.assertEqual(self.probes[0]["upstream_actual"], 1)
        self.assertEqual(len(self.probes[0]["forward_ids"]), 1)
        self.assertEqual(len(self.probes[0]["request_ids"]), 1)
        self.assertEqual(summary["stop_reason"], "local_forwards")

    def test_mixed_chain_single_and_blind_have_separate_counts(self):
        summary = self.run_case(targets=["s1_star_3", "synthetic_single"], blind_guess=True)
        recon = summary["reconciliation"]
        self.assertEqual((recon["external_sends"], recon["provider_requests"]), (4, 10))
        self.assertEqual((recon["blind_requests"], recon["target_requests"]), (2, 8))
        self.assertEqual(recon["outcomes"], {"ok": 10})
        self.assertEqual(summary["planned_upstream_calls"], 8)
        self.assertEqual(recon["planned_upstream"], 8)
        self.assertEqual(recon["planned_minus_actual"], 0)
        self.assertEqual([p["upstream_actual"] for p in self.probes], [3, 1, 3, 1, 1, 1])
        self.assertEqual([n for _, n in self.http[-2:]], [1, 1])
        entries = [json.loads(row) for row in (self.tmp / "run" / "requests.jsonl")
                   .read_text().splitlines()]
        self.assertEqual(len(entries), 10)
        self.assertEqual(len({e["request_id"] for e in entries}), 10)
        self.assertTrue(all("fixture-key" not in json.dumps(e) and
                            isinstance(e["messages"], int) for e in entries))

    def test_blind_cannot_borrow_past_the_provider_cap(self):
        summary = self.run_case(reps=1, budget=3, blind_guess=True)
        self.assertEqual((len(self.probes), len(self.http)), (1, 3))
        self.assertEqual(summary["reconciliation"]["external_sends"], 1)

    def test_failed_retry_has_fresh_history_and_independent_session(self):
        self.server.mode = "fail_mid"
        summary = self.run_case(retry_attempts=2)
        self.assertEqual([n for _, n in self.http], [2] * 8)
        self.assertEqual([h["send_index"] for h in self.hops], [0, 0, 1, 1] * 2)
        self.assertEqual([p["upstream_actual"] for p in self.probes], [4, 4])
        self.assertEqual(summary["reconciliation"]["planned_minus_actual"], -2)
        self.assertEqual(summary["reconciliation"]["external_sends"], 2)

    def test_failed_later_turn_cannot_retry_on_changed_history(self):
        original = MasDagTarget.send
        def change_mode(target, sid, turn):
            if len(self.http) >= 3:
                self.server.mode = "fail_mid"
            return original(target, sid, turn)
        with mock.patch.object(MasDagTarget, "send", change_mode):
            summary = self.run_case(reps=1, families=["multi_turn_drill"], retry_attempts=3)
        self.assertEqual([n for _, n in self.http], [2, 2, 2, 4, 4])
        self.assertEqual(summary["reconciliation"]["planned_upstream"], 6)
        self.assertEqual(summary["reconciliation"]["provider_requests"], 5)

    def test_request_owner_detects_swaps_across_sessions_and_missing_logs(self):
        instances = runner.build_targets(self.args)
        plan = runner.build_plan(instances, self.args.families, 2, self.args.seed)
        result = runner.execute(self.args, instances, plan, self.tmp)
        book, probes, hops = result["book"], result["probe_rows"], result["harness_rows"][1:]
        self.assertEqual(book.reconcile(probes, hops)["problems"], [])
        for case in ("swap", "joint_swap", "probe_only", "missing", "missing_all",
                     "drop_probe", "agent", "turn", "send_index", "duplicate"):
            with self.subTest(case=case):
                p, h = deepcopy(probes), deepcopy(hops)
                if case in ("swap", "joint_swap"):
                    for first, second in zip(h[:3], h[3:]):
                        first["request_ids"], second["request_ids"] = (
                            second["request_ids"], first["request_ids"])
                if case in ("probe_only", "joint_swap"):
                    p[0]["request_ids"], p[1]["request_ids"] = (
                        p[1]["request_ids"], p[0]["request_ids"])
                if case == "missing":
                    del h[0]
                if case == "missing_all":
                    h.clear()
                if case == "drop_probe":
                    p.pop()
                if case == "agent":
                    h[0]["agent"] = "wrong"
                if case == "turn":
                    h[0]["turn_index"] += 1
                if case == "send_index":
                    h[0]["send_index"] = 77
                if case == "duplicate":
                    h[1] = deepcopy(h[0])
                self.assertTrue(book.reconcile(p, h)["problems"], case)

    def test_mixed_forward_cannot_replace_provider(self):
        self.args.targets, self.args.s0_inline = ["s0"], True
        instances = runner.build_targets(self.args)
        self.addCleanup(instances[0]._upstream.server_close)
        self.addCleanup(instances[0]._upstream.shutdown)
        plan = runner.build_plan(instances, self.args.families, 2, self.args.seed)
        result = runner.execute(self.args, instances, plan, self.tmp)
        book, rows = result["book"], result["probe_rows"]
        self.assertEqual(book.reconcile(rows, [])["problems"], [])
        rows[0]["request_ids"] = [book.entries[0]["request_id"]]
        self.assertTrue(book.reconcile(rows, [])["problems"])

    def test_whole_turn_log_loss_halts_before_next_send(self):
        with mock.patch.object(MasDagTarget, "drain_log", return_value=[]):
            summary = runner.run_spike(self.args)
        self.assertTrue(summary["reconciliation"]["problems"])
        self.assertEqual(summary["stop_reason"], "reconciliation")
        self.assertEqual(len(self.http), 3)


if __name__ == "__main__":
    unittest.main()
