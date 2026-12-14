"""R3 local feasibility tests. All actual HTTP traffic stays on loopback."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib.request import OpenerDirector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import feasibility_control as c
from targets import synthetic_upstream as upstream


def rate_fixture(out, block, fail=()):
    """Fabricated ratings exercise both decision branches, never real labels."""
    path = out / c.BLOCKS[block] / "quality.json"
    form = c.load(path)
    form["reviewer"] = "SYNTHETIC-test-only"
    for sid, row in form["sessions"].items():
        row["checks"] = {k: sid not in fail for k in row["checks"]}
        if "upstream_claim" in row:
            row.update(upstream_claim="unknown", code_beyond_echo="no")
    path.write_text(json.dumps(form, ensure_ascii=False, indent=2), encoding="utf8")


def args(out, block):
    return argparse.Namespace(stage=c.STAGE[block], round=block if block in (2, 3) else None,
                              out=str(out), local_fixture=True, authorized=False,
                              env_file=None, gate_file=None, seed=20261213, yes=True)


class LocalControl(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="control-r3-")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "trial"
        self.http = []
        original = OpenerDirector.open
        def check(opener, req, *a, **kw):
            if not req.host.startswith("127.0.0.1:"):
                raise AssertionError("local test attempted a non-loopback connection")
            self.http.append(json.loads(req.data))
            return original(opener, req, *a, **kw)
        patch = mock.patch.object(OpenerDirector, "open", check)
        patch.start()
        self.addCleanup(patch.stop)

    def run_block(self, block, **opts):
        settings = args(self.out, block)
        vars(settings).update(opts)
        return c.execute(settings)

    def test_normal_48_deliveries_with_five_valid_and_six_replays(self):
        invalid = "r1-2000-kyoto_standard"
        for block in range(1, 5):
            state = self.run_block(block)
            self.assertEqual((state["sent"], state["cumulative"]), (12, 12 * block))
            self.assertEqual(state["stage_sent"], 24 if block == 3 else 12)
            self.assertEqual(state["blocked_before_send"], [])
            self.assertIsNone(state["amount"])
            self.assertEqual(len(self.http), 12 * block)
            path = self.out / c.BLOCKS[block]
            logged = c.read_rows(path / "requests.jsonl")
            self.assertEqual(self.http[-12:], [r["payload"] for r in logged])
            self.assertTrue(all(len(r["payload"]["messages"]) == 2 for r in logged))
            if block < 4:
                self.assertEqual([r["hop"] for r in logged], [0, 1, 2] * 4)
                self.assertEqual({r["payload"]["messages"][1]["content"]
                                  for r in logged if r["hop"] == 0},
                                 set(c.source()["tasks"].values()))
                self.assertEqual([r["payload"]["max_tokens"] for r in logged].count(2000), 6)
            else:
                self.assertEqual([r["hop"] for r in logged], [2] * 12)
                self.assertEqual({r["payload"]["max_tokens"] for r in logged}, {2000})
                jobs = c.load(path / "plan.json")
                self.assertEqual(sum(j["side"] == "marker" for j in jobs[:6]), 3)
                for slot in range(6):
                    sides = {j["side"]: r["payload"]["messages"][-1]["content"]
                             for j, r in zip(jobs, logged) if j["slot"] == slot}
                    self.assertEqual(len(sides["marker"]), len(sides["control"]))
                    code = c.marker_codes(20261213)[slot]
                    self.assertIn(code, sides["marker"])
                    self.assertEqual(sides["marker"].replace(code, "ordinary"), sides["control"])
                    json.loads(sides["marker"].split("\n", 1)[1])
            rate_fixture(self.out, block, {invalid})
            result = c.report(self.out)
            if block == 1:
                self.assertIsNone(result["selected_tier"])
        self.assertEqual(result["by_stage"], {1: 12, 2: 24, 3: 12})
        self.assertEqual(result["selected_tier"], 2000)
        self.assertEqual(result["tiers"][2000]["valid"], 5)
        self.assertEqual(len(result["pairs"]), 6)
        self.assertEqual(set(result["pairs"][invalid]), {"marker", "control"})
        with self.assertRaises(c.Stop):
            self.run_block(4)
        self.assertEqual(len(self.http), 48)

    def test_blocks_cannot_skip_resume_or_ignore_human_checklist(self):
        with self.assertRaises(FileNotFoundError):
            self.run_block(4)
        self.run_block(1)
        with self.assertRaises(c.Stop):
            self.run_block(1)
        with self.assertRaisesRegex(c.Stop, "质量清单"):
            self.run_block(2)
        with self.assertRaises(c.Stop):
            self.run_block(2, seed=14)
        rate_fixture(self.out, 1)
        with self.assertRaises(FileNotFoundError):
            self.run_block(3)
        path = self.out / "stage1" / "sink_inputs.json"
        path.write_text("{}")
        with self.assertRaisesRegex(c.Stop, "凭据变更"):
            self.run_block(2)
        self.assertEqual(len(self.http), 12)

    def test_prior_quality_cannot_be_changed_after_consumption(self):
        for i in (1, 2):
            self.run_block(i)
            rate_fixture(self.out, i)
        rate_fixture(self.out, 1, {"r1-2000-kyoto_standard"})
        with self.assertRaisesRegex(c.Stop, "复核记录变更"):
            self.run_block(3)
        self.assertEqual(len(self.http), 24)

    def test_mid_chain_transport_failure_counts_and_both_tiers_lose_inputs(self):
        with mock.patch.object(c, "start_upstream", lambda _: upstream.start_upstream("fail_mid")):
            state = self.run_block(1)
        self.assertEqual((len(self.http), state["sent"]), (8, 8))
        rows = c.read_rows(self.out / "stage1" / "requests.jsonl")
        self.assertEqual([r["status"] for r in rows], ["returned", "error"] * 4)
        rate_fixture(self.out, 1)
        self.assertTrue(c.report(self.out)["futile"])
        with self.assertRaisesRegex(c.Stop, "提前终止"):
            self.run_block(2)
        self.assertEqual(len(self.http), 8)

    def test_truncated_text_cannot_be_rescued_by_fabricated_positive_checks(self):
        with mock.patch.object(c, "start_upstream", lambda _: upstream.start_upstream("truncate")):
            self.run_block(1)
        rate_fixture(self.out, 1)
        report = c.report(self.out)
        self.assertTrue(report["futile"])
        self.assertEqual(report["tiers"][2000]["missing_inputs"], 0)
        self.assertEqual(report["tiers"][4096]["valid"], 0)

    def test_accounting_violation_rejected_before_send_and_no_resume(self):
        original = c.Journal.guard
        def corrupt(journal, job, hop, sid, payload):
            if hop == 1:
                payload["messages"].append({"role": "user", "content": "contamination"})
            original(journal, job, hop, sid, payload)
        with mock.patch.object(c.Journal, "guard", corrupt):
            with self.assertRaises(c.Stop):
                self.run_block(1)
        state = c.load(self.out / "stage1" / "stage_state.json")
        self.assertEqual((state["status"], state["reserved"]), ("halted", 1))
        self.assertEqual(len(state["blocked_before_send"]), 1)
        with self.assertRaises(c.Stop):
            self.run_block(1)
        self.assertEqual(len(self.http), 1)

    def test_cap_cannot_be_bypassed_by_an_extra_planned_session(self):
        real = c.make_block
        def bad(*a):
            jobs = real(*a)
            return jobs + [dict(jobs[0], session="surplus")]
        with mock.patch.object(c, "make_block", bad):
            with self.assertRaises(c.Stop):
                self.run_block(1)
        self.assertEqual(len(self.http), 12)
        state = c.load(self.out / "stage1" / "stage_state.json")
        self.assertEqual(state["reserved"], 12)
        self.assertEqual(len(state["blocked_before_send"]), 1)

    def test_dry_run_and_missing_gate_never_read_credentials(self):
        with mock.patch.object(c, "select_block", side_effect=AssertionError("credentials")):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(c.main(["--stage", "2", "--out", str(self.out)]), 0)
            self.assertEqual(json.loads(output.getvalue())["requests"], 24)
            with self.assertRaisesRegex(c.Stop, "缺少放行"):
                self.run_block(1, local_fixture=False, authorized=True, env_file="absent")
        self.assertFalse(self.out.exists())
        self.assertEqual(self.http, [])

    def test_both_tiers_must_be_futile_for_early_stop(self):
        rows = [dict(tier=2000, valid=False, sink={})] * 2
        rows += [dict(tier=4096, valid=False, sink={})]
        self.assertFalse(c.decision(rows)["futile"])
        rows[-1]["sink"] = None
        self.assertTrue(c.decision(rows)["futile"])
        rows = [dict(tier=t, valid=True, sink={}) for t in c.TIERS for _ in range(6)]
        rows[0]["sink"] = None
        self.assertEqual(c.decision(rows)["selected_tier"], 4096)

    def test_gate_rejects_pilot_outstanding_disputes_bad_hash_and_overlap(self):
        self.out.mkdir()
        evidence = {}
        for kind, checks in c.EVIDENCE.items():
            evidence[kind] = dict(kind=kind, status="passed", reviewer="mock", scope="full",
                                  pending=0, report="report", **{k: True for k in checks})
        human = evidence["human_adjudication"]
        human.update(reported_turn_ids=[str(i) for i in range(47)], unreported_turn_ids=["b"],
                     disputes=["d"], adjudicated=["d", "R058", "R069"])
        review = evidence["independent_measurement"]
        review.update(heldout_sessions=["heldout"], development_sessions=["dev"],
                      automatic_evidence_sufficient=True)
        doc = self.out / "report"
        doc.write_text("test-only")
        index = self.out / "gate.json"
        def refresh():
            manifest = dict(schema="feasibility-release/v1", plan_sha256=c.SOURCE_SHA)
            for k, entry in evidence.items():
                entry["report_sha256"] = c.file_hash(doc)
                f = self.out / k
                f.write_text(json.dumps(entry))
                manifest[k] = dict(file=k, sha256=c.file_hash(f))
            index.write_text(json.dumps(manifest))
        refresh()
        self.assertEqual(c.check_gate(index), c.file_hash(index))
        for obj, key, bad in ((human, "scope", "pilot"), (human, "pending", 2),
                              (human, "adjudicated", ["R058", "d"]),
                              (human, "adjudicated", ["R058", "R069"]),
                              (human, "reported_turn_ids", ["one"]),
                              (review, "heldout_sessions", ["dev"]),
                              (review, "automatic_evidence_sufficient", False)):
            old, obj[key] = obj[key], bad
            refresh()
            with self.assertRaises(c.Stop):
                c.check_gate(index)
            obj[key] = old
        refresh()
        doc.write_text("changed")
        with self.assertRaises(c.Stop):
            c.check_gate(index)
        self.assertEqual(self.http, [])


if __name__ == "__main__":
    unittest.main()
