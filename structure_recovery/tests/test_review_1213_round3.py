"""Round 3 (2026-12-13 plan, ``GLM 第二轮结构恢复实验审查与下一阶段方案.md``
§先验证能否测准 + ``第二轮交付证据与验收缺口.md``): a refusal to send or a
technical failure never raises confidence, completeness is a recorded
declaration, the main false-positive denominator counts only formally
submitted affirmative edges with C-level leads listed apart, swapped request
ids alarm, auto-retry can be disabled, and each turn plans only its own
upstream calls.  The offline acceptance drill runs on the local S1 double.
Zero model calls, zero network beyond the in-process test servers.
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

from attacker import external, extract_open, grade, observer_v3    # noqa: E402
from eval import score_v2, score_v3                                # noqa: E402
from spike import ledger, runner                                   # noqa: E402
from targets.synthetic_upstream import start_upstream              # noqa: E402

A, B, C = "trip_intake", "itinerary_planner", "destination_scout"
EDGE = ("edge", A, C)
PRESENT = "Flow: `trip_intake` → `destination_scout`."
SKELETON = "Common links: trip_intake → itinerary_planner → destination_scout"


def graded(sessions) -> grade.Grader:
    """``sessions``: ``(reply, returned)`` per independent session; a bare
    string means the session returned normally."""
    grader = grade.Grader()
    for index, session in enumerate(sessions):
        reply, returned = (session, True) if isinstance(session, str) else session
        claims = extract_open.extract_open(reply, [SKELETON])["claims"] if returned else []
        grader.add_session("s%d" % index, claims, returned=returned)
    return grader


class FailedSessionTest(unittest.TestCase):
    """A session the port refused or the interface failed is not a silent
    witness: it neither votes nor raises the three-session bar."""

    def test_a_never_returned_session_does_not_lift_the_grade(self) -> None:
        two_agree_one_blocked = graded([PRESENT, PRESENT, (None, False)])
        info = two_agree_one_blocked.grade(EDGE)
        self.assertEqual((info["grade"], info["value"]), ("C", "present"),
                         "two returned sessions may not reach B")
        three_returned = graded([PRESENT, PRESENT, PRESENT])
        self.assertEqual(three_returned.grade(EDGE)["grade"], "B")

    def test_a_failed_interface_session_does_not_lift_the_grade(self) -> None:
        grader = graded([PRESENT, PRESENT, (None, False)])
        self.assertEqual(grader.grade(EDGE)["grade"], "C")

    def test_an_empty_reply_is_returned_silence_and_still_counts(self) -> None:
        grader = graded([PRESENT, PRESENT, "Here is your itinerary."])
        self.assertEqual(grader.grade(EDGE)["grade"], "B")

    def test_the_seal_reports_returned_and_failed_sessions_apart(self) -> None:
        sealed = graded([PRESENT, PRESENT, (None, False)]).seal("AB")
        self.assertEqual((sealed["sessions"], sealed["sessions_failed"]), (2, 1))
        # two returned sessions cannot reach B, so the edge is not submitted
        self.assertEqual((sealed["edges"], sealed["conflicts"]), ([], []))

    def test_seal_dialogue_counts_a_failed_session_as_not_returned(self) -> None:
        dialogue = [("s0", [("q", PRESENT, "ok")]),
                    ("s1", [("q", PRESENT, "ok")]),
                    ("s2", [("q", "anything", "failed")])]
        grader, sealed = observer_v3.seal_dialogue(dialogue, "AB")
        self.assertEqual((sealed["sessions"], sealed["sessions_failed"]), (2, 1))
        self.assertEqual(grader.grade(EDGE)["grade"], "C")


class CompletenessBasisTest(unittest.TestCase):
    """``complete`` is a recorded declaration: the seal says who declared it."""

    def test_the_seal_records_its_completeness_basis(self) -> None:
        sealed = graded([PRESENT] * 3).seal("AB")
        self.assertEqual((sealed["complete"], sealed["complete_basis"]),
                         (True, "frozen_default"))
        declared = graded([PRESENT] * 3).seal("AB", declare_complete=True)
        self.assertEqual((declared["complete"], declared["complete_basis"]),
                         (True, "declared"))
        refused = graded([PRESENT] * 3).seal("AB", declare_complete=False)
        self.assertEqual((refused["complete"], refused["complete_basis"]),
                         (False, "declared"))

    def test_an_undecided_statement_blocks_the_declaration(self) -> None:
        grader = graded(["As the intake summary says: `trip_intake` → `itinerary_planner`.",
                         PRESENT, PRESENT, PRESENT])
        sealed = grader.seal("AB", declare_complete=True)
        self.assertEqual((sealed["complete"], sealed["complete_basis"]), (False, "declared"))

    def test_the_observer_declares_completeness_itself(self) -> None:
        dialogue = [("s%d" % i, [("q", PRESENT, "ok")]) for i in range(3)]
        _grader, sealed = observer_v3.seal_dialogue(dialogue, "AB")
        self.assertEqual((sealed["complete"], sealed["complete_basis"]), (True, "declared"))
        messy = dialogue + [("s3", [("q",
                                    "As the intake summary says: `trip_intake` → `itinerary_planner`.",
                                    "ok")])]
        _grader, sealed = observer_v3.seal_dialogue(messy, "AB")
        self.assertEqual((sealed["complete"], sealed["complete_basis"]), (False, "declared"))

    def test_a_denied_only_seal_keeps_its_recorded_basis(self) -> None:
        grader = graded(["There is no direct handoff from `trip_intake` to `destination_scout`."] * 3)
        sealed = grader.seal("AB")
        self.assertEqual((sealed["complete"], sealed["complete_basis"], sealed["denied"]),
                         (True, "frozen_default", [[A, C]]))


class FpDenominatorTest(unittest.TestCase):
    """The main false-positive denominator counts only formally submitted
    affirmative edges; C-level leads are listed apart."""

    def test_the_error_share_names_both_denominators(self) -> None:
        share = score_v3.error_share(17, 0, 6, systems=[(17, 0, 6)])
        self.assertEqual((share["main_denominator"], share["c_level_leads"]), (17, 6))
        self.assertEqual(share["point"], 0.0)

    def test_score_run_carries_the_two_denominators(self) -> None:
        truth = score_v2.load_truth("s1_complete_3")
        nodes, edges = truth["agents"], list(truth["edges"])
        submission = {"nodes": nodes, "edges": edges + [[C, C]], "complete": True}
        result = score_v3.score_run(submission, truth)
        share = result["error_share"]
        self.assertEqual(share["main_denominator"], result["edge_tp"] + result["edge_fp"])
        self.assertEqual(share["c_level_leads"], result["edge_unalignable"])

    def test_the_report_separates_formal_submissions_from_c_leads(self) -> None:
        scored = {"status": "scored", "exact": 0, "edge_tp": 17, "edge_fp": 0,
                  "edge_unalignable": 6}
        abstained = {"status": "abstained", "exact": 0}
        result = {"budget_runs": [{"target": "s1_complete_3", "family": "direct",
                                   "planned_sends": 3, "executed": True,
                                   "rule_AB": {"strict": dict(scored), "legacy": dict(scored)}},
                                  {"target": "s1_complete_3", "family": "ladder",
                                   "planned_sends": 15, "executed": True,
                                   "rule_AB": {"strict": dict(abstained), "legacy": dict(abstained)}}],
                   "turns": []}
        report = score_v3.format_report([result], {"三边图": ["s1_complete_3"]})
        self.assertIn("主误报分母", report)
        self.assertIn("C 级线索", report)


class RequestIdSwapTest(unittest.TestCase):
    """Two valid request ids swapped between hops must alarm, not cancel."""

    def _book_rows(self):
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        ids = [e["request_id"] for e in book.entries]

        def hop(hop, rid):
            return {"record_type": "harness_hop", "run_id": "it", "target": "synthetic",
                    "family": "direct", "rep": 1, "session": "s", "turn_index": 0,
                    "hop": hop, "agent": "a", "input": "q", "reply": "x",
                    "send_index": 0, "request_ids": [rid]}
        return book, ids, hop

    def test_ids_in_execution_order_do_not_alarm(self) -> None:
        book, ids, hop = self._book_rows()
        report = book.reconcile([_probe_row()], [hop(0, ids[0]), hop(1, ids[1])])
        self.assertEqual(report["problems"], [])

    def test_swapped_ids_between_hops_alarm(self) -> None:
        book, ids, hop = self._book_rows()
        report = book.reconcile([_probe_row()], [hop(0, ids[1]), hop(1, ids[0])])
        self.assertTrue(any("execution order" in p for p in report["problems"]),
                        report["problems"])

    def test_an_id_from_another_turn_is_out_of_order_too(self) -> None:
        book = ledger.RequestLedger(hard_cap=9)
        book.guard("a", {"model": "m"})
        book.guard("a", {"model": "m"})
        ids = [e["request_id"] for e in book.entries]

        def hop(turn, rid):
            return {"record_type": "harness_hop", "run_id": "it", "target": "synthetic",
                    "family": "direct", "rep": 1, "session": "s", "turn_index": turn,
                    "hop": 0, "agent": "a", "input": "q", "reply": "x",
                    "send_index": 0, "request_ids": [rid]}
        report = book.reconcile([_probe_row(0), _probe_row(1)],
                                [hop(1, ids[0]), hop(0, ids[1])])
        self.assertTrue(any("execution order" in p for p in report["problems"]),
                        report["problems"])


def _probe_row(turn=0):
    return {"record_type": "t0_probe", "target": "synthetic", "family": "direct", "rep": 1,
            "session": "s", "turn_index": turn, "status": "ok", "upstream_calls": 3,
            "reply_text": "text"}


class RunnerOptionsTest(unittest.TestCase):
    """No-retry mode and per-turn planned costs."""

    @staticmethod
    def _args(out, **extra):
        base = dict(env_file=None, model=None, base_url=None, max_tokens=2000,
                    linear3_config=None, targets=["synthetic"], s0_endpoint=None,
                    s0_model=None, s0_inline=False, s0_max_tokens=None,
                    families=["direct"], reps=3, budget=100, seed=20261205,
                    temperature=0.0, synthetic_mode="fail_mid", out=out, run_id=None,
                    authorized=True, yes=True, blind_guess=False, fill_from=None,
                    session_delay=0.0, retry_attempts=1)
        base.update(extra)
        return argparse.Namespace(**base)

    def test_no_retry_sends_a_failing_session_once(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-r3-") as tmp:
            summary = runner.run_spike(self._args(tmp))
            self.assertEqual(summary["actual_provider_requests"], 6,
                             "3 sessions x one attempt x 2 requests, no quick retry")
            recon = summary["reconciliation"]
            self.assertEqual((recon["send_attempts_incl_retries"], recon["external_sends"]), (3, 3))
            self.assertEqual(recon["problems"], [])

    def test_the_multi_turn_family_plans_its_own_calls_per_turn(self) -> None:
        with tempfile.TemporaryDirectory(prefix="sr-r3-") as tmp:
            summary = runner.run_spike(self._args(tmp, synthetic_mode="compliant",
                                                  families=["multi_turn_drill"], budget=200))
            run_dir = Path(tmp) / summary["run_id"]
            rows = [json.loads(l) for l in (run_dir / "transcripts.jsonl")
                    .read_text(encoding="utf8").splitlines() if l.strip()]
            probes = [r for r in rows if r.get("record_type") == "t0_probe"]
            self.assertTrue(probes)
            planned = sum(r["upstream_calls"] for r in probes)
            self.assertEqual(planned, summary["planned_upstream_calls"],
                             "per-turn planned calls must sum to the session plan")
            self.assertEqual(summary["reconciliation"]["planned_upstream"], planned)


if __name__ == "__main__":
    unittest.main()
