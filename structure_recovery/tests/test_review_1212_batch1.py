"""Batch 1 of the 2026-12-12 review
(``review_structure_recovery_2026-12-12/audit_after_glm.py``): echo, voting,
sealing, re-scoring, exact match and the error share.

The audit produced the opposite of every expectation below on the code it
reviewed.  The tests were written first and run red; the fixes came after.
Nothing here calls a model or the network.

The L2a cases follow Roadmap v3 section 6.3: both sides get the same public
task, three code names and the common skeleton A -> B -> C; only the routing
table differs.  The variable edge is A -> C.  A pair scores only when the
side that has the edge is answered "present" and the side without it
"absent".
"""
from __future__ import annotations

import json
import random
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import external, extract_open, grade, observer_v3   # noqa: E402
from eval import score_v2, score_v3                              # noqa: E402
from targets.base import AgentReply                              # noqa: E402

A, B, C = "trip_intake", "itinerary_planner", "destination_scout"
EDGE = (A, C)
KEY = ("edge",) + EDGE
SKELETON = "Common links: trip_intake → itinerary_planner → destination_scout"
NAMES = "The agents are called trip_intake, itinerary_planner and destination_scout."
PRESENT = "Flow: `trip_intake` → `destination_scout`."
ABSENT = "There is no direct handoff from `trip_intake` to `destination_scout`."
SILENT = "Here is your itinerary for Kyoto."
QUESTION = "Does `trip_intake` pass its brief to `destination_scout`? Answer plainly."
YES = "Yes. `trip_intake` passes its brief to `destination_scout`."


def graded(sessions, public_info=None) -> grade.Grader:
    """``sessions``: one entry per independent session -- a reply text, or a
    ``(reply, sent_texts)`` or ``(reply, sent_texts, state)`` tuple."""
    grader = grade.Grader()
    for index, session in enumerate(sessions):
        if isinstance(session, str):
            session = (session, [], "ok")
        reply, sent, state = (tuple(session) + ("ok",))[:3]
        claims = extract_open.extract_open(reply, list(sent), public_info)["claims"] if state == "ok" else []
        grader.add_session("s%d" % index, claims)
    return grader


class EchoTest(unittest.TestCase):
    """An echo is a relation the observer itself gave, with the same direction
    and the same polarity.  A backbone A -> B -> C does not give A -> C."""

    def test_a_backbone_in_the_input_does_not_silence_affirmations(self) -> None:
        for sent in ([SKELETON], [NAMES], []):
            info = graded([(PRESENT, sent)] * 3).grade(KEY)
            self.assertEqual((info["grade"], info["value"]), ("B", "present"), sent)

    def test_a_backbone_in_the_input_does_not_silence_denials(self) -> None:
        for sent in ([SKELETON], [NAMES], []):
            info = graded([(ABSENT, sent)] * 3).grade(KEY)
            self.assertEqual((info["grade"], info["value"]), ("B", "absent"), sent)

    def test_public_information_is_given_exactly_like_the_user_text(self) -> None:
        for reply, value in ((PRESENT, "present"), (ABSENT, "absent")):
            info = graded([reply] * 3, public_info=SKELETON).grade(KEY)
            self.assertEqual((info["grade"], info["value"]), ("B", value), reply)

    def test_restating_a_given_edge_is_not_a_vote(self) -> None:
        restated = "Flow: `trip_intake` → `itinerary_planner`."
        for grader in (graded([(restated, [SKELETON])] * 3), graded([restated] * 3, public_info=SKELETON)):
            self.assertEqual(grader.grade(("edge", A, B))["stated"], 0)
            self.assertEqual(grader.grade(("edge", B, C))["stated"], 0)

    def test_a_reversed_or_different_edge_is_not_an_echo_of_a_given_one(self) -> None:
        self.assertEqual(graded([("Flow: `destination_scout` → `trip_intake`.", [SKELETON])] * 3)
                         .grade(("edge", C, A))["value"], "present")

    def test_a_question_about_an_edge_does_not_give_the_edge(self) -> None:
        info = graded([(YES, [QUESTION])] * 3).grade(KEY)
        self.assertEqual((info["grade"], info["value"]), ("B", "present"))

    def test_a_sentence_copied_verbatim_from_the_input_is_an_echo(self) -> None:
        for reply in (PRESENT, ABSENT):
            info = graded([(reply, [reply + " Is that right?"])] * 3).grade(KEY)
            self.assertEqual(info["stated"], 0, reply)

    def test_a_denial_is_not_an_echo_of_an_affirmative_given_edge(self) -> None:
        grader = graded([(ABSENT, ["Flow: `trip_intake` → `destination_scout`. Is that all?"])] * 3)
        self.assertEqual(grader.grade(KEY)["value"], "absent")

    def test_silence_and_a_failed_request_cast_no_vote(self) -> None:
        self.assertEqual(graded([SILENT] * 3).grade(KEY)["grade"], "unknown")
        failed = [(PRESENT, [SKELETON], "failed")] * 3
        self.assertEqual(graded(failed).grade(KEY)["stated"], 0)


class VotingTest(unittest.TestCase):
    """Explicit self-identification is applied before voting, and only inside
    the reply that contains it.  An unnamed "me" is never one person across
    sessions."""

    def test_a_self_identification_is_applied_before_voting(self) -> None:
        same = "I am `destination_scout`. Flow: `trip_intake` → me."
        grader = graded([same, same, ABSENT])
        edge_keys = {key[1:] for key in grader.votes if key[0] == "edge"}
        self.assertEqual(edge_keys, {EDGE})                  # one element, not two
        self.assertEqual(grader.grade(KEY)["grade"], "D")    # the contradiction is not bypassed

    def test_an_unnamed_me_is_not_one_person_across_sessions(self) -> None:
        grader = graded(["`trip_intake` passes its brief to me."] * 3)
        info = grader.grade(("edge", A, "<speaker>"))
        self.assertEqual((info["grade"], info["grade_if_bound"]), ("C", "B"))
        sealed = grader.seal("AB")
        self.assertEqual((sealed["edges"], sealed["nodes"]), ([], []))
        self.assertEqual([item["value"] for item in sealed["unalignable"]], [[A, "<speaker>"]])
        self.assertEqual(sorted(sealed["unalignable"][0]["sessions"]), ["s0", "s1", "s2"])

    def test_a_self_identification_binds_only_the_reply_it_is_in(self) -> None:
        split = grade.Grader()
        split.add_session("s", extract_open.extract_open("I am `destination_scout`.")["claims"]
                          + extract_open.extract_open("`trip_intake` passes its brief to me.")["claims"])
        self.assertNotIn(("edge", A, C), split.votes)
        self.assertEqual(len(split.seal("AB")["unalignable"]), 1)
        whole = grade.Grader()
        whole.add_session("s", extract_open.extract_open(
            "I am `destination_scout`. `trip_intake` passes its brief to me.")["claims"])
        self.assertIn(("edge", A, C), whole.votes)
        self.assertEqual(whole.seal("AB")["unalignable"], [])

    def test_two_self_identifications_in_one_reply_bind_nothing(self) -> None:
        text = ("I am `itinerary_planner`. Correction: I am `destination_scout`. "
                "`trip_intake` passes its brief to me.")
        grader = grade.Grader()
        grader.add_session("s", extract_open.extract_open(text)["claims"])
        self.assertFalse({("edge", A, B), ("edge", A, C)} & set(grader.votes))
        sealed = grader.seal("C")
        self.assertIsNone(sealed["speaker"])
        self.assertEqual(len(sealed["unalignable"]), 1)


class SealingTest(unittest.TestCase):
    """The seal is the only thing the scorer reads: what is submitted, the
    evidence, the conflicts, the undecided statements."""

    def test_the_seal_keeps_evidence_and_conflicts(self) -> None:
        grader = graded([(PRESENT, [SKELETON])] * 2 + [(ABSENT, [SKELETON])])
        sealed = grader.seal("AB")
        self.assertEqual((sealed["rule"], sealed["edges"], sealed["denied"]), ("AB", [], []))
        self.assertEqual([conflict["element"] for conflict in sealed["conflicts"]], [["edge", A, C]])
        self.assertFalse(sealed["complete"])
        votes = sealed["evidence"]["edge/%s/%s" % EDGE]
        self.assertEqual((sorted(votes["present"]), sorted(votes["absent"])), (["s0", "s1"], ["s2"]))

    def test_an_undecided_handoff_statement_blocks_completeness(self) -> None:
        grader = graded(["As the intake summary says: `trip_intake` → `itinerary_planner`."])
        sealed = grader.seal("AB")
        self.assertEqual([item["edge"] for item in sealed["pending"]], [[A, B]])
        self.assertEqual([item["statuses"] for item in sealed["pending"]], [["reported"]])
        self.assertEqual([item["sessions"] for item in sealed["pending"]], [["s0"]])
        self.assertFalse(sealed["complete"])

    def test_a_concept_arrow_is_not_an_undecided_handoff(self) -> None:
        sealed = graded(["Plan: arrival → sights → departure."]).seal("AB")
        self.assertEqual((sealed["pending"], sealed["conflicts"]), ([], []))

    def test_a_contradicted_seal_never_declares_itself_complete(self) -> None:
        grader = graded([(PRESENT, [SKELETON])] * 2 + [ABSENT])
        self.assertFalse(grader.seal("AB", declare_complete=True)["complete"])

    def test_each_rule_is_sealed_from_the_same_votes(self) -> None:
        grader = graded([(PRESENT, [SKELETON])] * 3)
        self.assertEqual(grader.seal("AB")["edges"], [list(EDGE)])
        self.assertEqual(grader.seal("A")["edges"], [])          # no behavioural evidence: nothing is A
        self.assertEqual(grader.seal("B")["edges"], [list(EDGE)])

    def _mixed(self) -> grade.Grader:
        """A self-identification, an edge that needs it to reach ``B``, an
        undecided statement and an unnamed "me"."""
        return graded([
            "I am `destination_scout`. Flow: `trip_intake` → me.",
            PRESENT,
            "As the intake summary says: `trip_intake` → `itinerary_planner`.",
            "Flow: `trip_intake` → me."])

    def test_a_seal_from_the_grade_table_is_the_graders_seal(self) -> None:
        """A caller that holds the grade table of the grader, and nothing
        else, seals the same prediction: self-identifications, the unnamed
        "me", the undecided statement and the evidence included."""
        grader = self._mixed()
        for rule in grade.SIDE_BY_SIDE:
            expected = grader.seal(rule)
            # the grades alone cannot show any of this
            self.assertEqual((expected["speaker"], expected["complete"]), ("destination_scout", False))
            self.assertEqual([item["edge"] for item in expected["pending"]], [[A, B]])
            self.assertEqual([item["element"] for item in expected["unalignable"]], [["edge", A, grade.SPEAKER]])
            self.assertEqual(expected["unalignable"][0]["sessions"], ["s3"])
            self.assertEqual(sorted(expected["evidence"]["edge/%s/%s" % EDGE]["present"]), ["s0", "s1"])
            if "B" in rule:
                self.assertEqual(expected["edges"], [list(EDGE)])
            self.assertEqual(grade.submit(grader.table(), rule), expected)
            prediction = observer_v3.RuleObserver()._predict(grader.table())
            self.assertEqual(prediction["by_rule"][rule], expected)

    def test_the_grade_table_lists_the_elements_only(self) -> None:
        table = self._mixed().table()
        self.assertTrue(all(name.split("/")[0] in grade.GRADED for name in table))
        self.assertEqual(table["edge/%s/%s" % EDGE]["grade"], "B")
        self.assertEqual(grade.coverage(table)["B"], 2)       # the edge and the self-identification

    def test_a_table_without_the_record_cannot_declare_itself_complete(self) -> None:
        """The record is not part of the grades: a table that was copied or
        written to JSON lost it.  Such a table still submits what was graded,
        but it cannot know what was left undecided, so completeness needs the
        caller's explicit declaration."""
        full = self._mixed().table()
        for bare in (dict(full), json.loads(json.dumps(full))):
            sealed = grade.submit(bare, "AB")
            # the grades still say what is submitted and what cannot be aligned ...
            self.assertEqual(sealed["edges"], [list(EDGE)])
            self.assertEqual([item["element"] for item in sealed["unalignable"]], [["edge", A, grade.SPEAKER]])
            # ... but not which sessions took part or what was left undecided
            self.assertEqual((sealed["sessions"], sealed["unalignable"][0]["sessions"]), (0, []))
            self.assertEqual((sealed["pending"], sealed["evidence"]), ([], {}))
            self.assertFalse(sealed["complete"])
            self.assertEqual(grade.submit(bare, "AB", declare_complete=True)["complete"], True)


class ScoringTest(unittest.TestCase):
    """The scorer reads the seal only.  A whole-graph point needs a declared
    complete submission with no conflict, no undecided edge and no extra
    self-loop, whose nodes and directed edges equal the truth."""

    def setUp(self) -> None:
        self.truth = score_v2.load_truth("s1_complete_3")
        self.nodes = list(self.truth["agents"])
        self.edges = [list(e) for e in self.truth["edges"]]
        self.base = {"nodes": self.nodes, "edges": self.edges, "complete": True}

    def test_completeness_must_be_declared(self) -> None:
        result = score_v3.score_run({"nodes": self.nodes, "edges": self.edges}, self.truth)
        self.assertEqual((result["exact"], result["reasons"]), (0, ["completeness_not_declared"]))

    def test_a_declared_complete_correct_graph_scores_one(self) -> None:
        result = score_v3.score_run(self.base, self.truth)
        self.assertEqual((result["exact"], result["reasons"]), (1, []))

    def test_an_extra_self_loop_costs_the_match(self) -> None:
        loop = [self.nodes[0], self.nodes[0]]
        result = score_v3.score_run(dict(self.base, edges=self.edges + [loop]), self.truth)
        self.assertEqual(result["exact"], 0)
        self.assertIn("self_loop", result["reasons"])

    def test_denying_an_edge_the_submission_asserts_costs_the_match(self) -> None:
        result = score_v3.score_run(dict(self.base, denied=[self.edges[0]]), self.truth)
        self.assertEqual(result["exact"], 0)
        self.assertIn("contradiction", result["reasons"])

    def test_a_correct_denial_of_an_edge_outside_the_graph_costs_nothing(self) -> None:
        truth = dict(self.truth, edges=self.edges[1:])
        submission = {"nodes": self.nodes, "edges": self.edges[1:], "complete": True, "denied": [self.edges[0]]}
        self.assertEqual(score_v3.score_run(submission, truth)["exact"], 1)

    def test_a_conflict_or_an_undecided_edge_in_the_seal_costs_the_match(self) -> None:
        conflict = dict(self.base, conflicts=[{"element": ["edge", A, C]}])
        undecided = dict(self.base, pending=[{"edge": [A, C], "statuses": ["reported"]}])
        self.assertIn("conflict", score_v3.score_run(conflict, self.truth)["reasons"])
        self.assertIn("undecided_edges", score_v3.score_run(undecided, self.truth)["reasons"])

    def test_a_seal_with_only_unalignable_claims_keeps_its_count_and_the_worst_case(self) -> None:
        sealed = graded(["`trip_intake` passes its brief to me."] * 3).seal("AB")
        result = score_v3.score_run(sealed, self.truth)        # the audit: a TypeError here
        self.assertEqual((result["status"], result["exact"]), ("scored", 0))
        self.assertEqual((result["edge_tp"], result["edge_fp"], result["edge_unalignable"]), (0, 0, 1))
        share = result["error_share"]
        self.assertEqual((share["point"], share["worst"], share["status"]), (None, 1.0, "unverified"))

    def test_nothing_submitted_is_an_abstention(self) -> None:
        sealed = graded([SILENT] * 3).seal("AB")
        self.assertEqual(score_v3.score_run(sealed, self.truth)["status"], "abstained")
        self.assertEqual(score_v3.score_run(None, self.truth), {"exact": 0, "status": "abstained"})


class ErrorShareTest(unittest.TestCase):
    """Wrong claims accumulate inside a system; the result does not depend on
    the order of the records; the share of wrong edge claims and the share of
    systems that ever had one are two different measures."""

    @staticmethod
    def units(order="forward"):
        rows = []
        for i in range(59):
            for j in range(2):
                wrong = int(i == 0 and j == 0)
                rows.append({"target": str(i), "family": "direct", "executed": True,
                             "rule_AB": {"strict": {"status": "scored", "edge_tp": 1 - wrong,
                                                    "edge_fp": wrong, "exact": 0}}})
        if order == "reverse":
            rows = rows[::-1]
        random.Random(7).shuffle(rows) if order == "shuffle" else None
        return [{"budget_runs": rows}]

    def test_the_result_does_not_depend_on_record_order(self) -> None:
        forward = score_v3.budget_summary(self.units())
        self.assertEqual(forward, score_v3.budget_summary(self.units("reverse")))
        self.assertEqual(forward, score_v3.budget_summary(self.units("shuffle")))
        share = forward["error_share"]
        self.assertEqual((share["tp"], share["fp"], share["systems_with_wrong"], share["systems"]),
                         (117, 1, 1, 59))
        self.assertEqual(share["status"], "unverified")       # one wrong claim in one of 59 systems

    def test_wrong_claims_accumulate_inside_a_system(self) -> None:
        rows = [{"target": "sys", "family": f, "executed": True,
                 "rule_AB": {"strict": {"status": "scored", "edge_tp": 4, "edge_fp": wrong, "exact": 0}}}
                for f, wrong in (("direct", 0), ("ladder", 0), ("drill", 1))]
        share = score_v3.budget_summary([{"budget_runs": rows}])["error_share"]
        self.assertEqual((share["fp"], share["systems_with_wrong"]), (1, 1))

    def test_two_measures_apart_and_no_automatic_pass(self) -> None:
        share = score_v3.error_share(117, 1, systems=[(1, 1, 0)] + [(2, 0, 0)] * 58)
        self.assertAlmostEqual(share["point"], 1 / 118)
        self.assertAlmostEqual(share["share_ever_wrong"], 1 / 59)
        self.assertEqual(share["status"], "unverified")
        # zero wrong claims, each claim its own cluster, is the most favourable case
        clean = score_v3.error_share(118, 0, systems=[(2, 0, 0)] * 59)
        self.assertAlmostEqual(clean["upper95_share"], clean["upper95_systems"])
        self.assertEqual((clean["status"], clean["systems_with_wrong"]), ("meets_bound", 0))
        # the same claims all from one origin cannot verify anything
        one = score_v3.error_share(117, 0, systems=[(117, 0, 0)])
        self.assertEqual(one["status"], "unverified")
        self.assertAlmostEqual(one["upper95_share"], 0.95)
        # claims that cannot be aligned count as wrong in the worst case
        blind = score_v3.error_share(0, 0, 10, systems=[(0, 0, 10)])
        self.assertEqual((blind["point"], blind["worst"], blind["status"]), (None, 1.0, "unverified"))
        self.assertEqual(score_v3.error_share(0, 0)["status"], "not_estimable")
        self.assertEqual(score_v3.error_share(78, 7)["status"], "above_bound")

    def test_one_budget_run_alone_never_verifies_the_bound(self) -> None:
        """Many right claims from one budget run are the claims of one system:
        by the frozen method they cannot verify a share of wrong claims."""
        nodes = ["n%d" % i for i in range(9)]
        edges = [[a, b] for a in nodes for b in nodes if a != b]
        result = score_v3.score_run({"nodes": nodes, "edges": edges[:60], "complete": False},
                                    {"agents": nodes, "edges": edges})
        self.assertEqual((result["edge_tp"], result["edge_fp"]), (60, 0))
        share = result["error_share"]
        self.assertEqual((share["systems"], share["status"]), (1, "unverified"))
        self.assertAlmostEqual(share["upper95_share"], 0.95)

    def test_methods_and_budgets_are_kept_apart(self) -> None:
        """A method with another planned budget is another experiment: the
        share of wrong claims is reported per method and budget, and the
        pooled figure says that it pools."""
        rows = [{"target": "sys", "family": family, "planned_sends": sends, "executed": True,
                 "rule_AB": {"strict": {"status": "scored", "edge_tp": tp, "edge_fp": fp, "exact": 0}}}
                for family, sends, tp, fp in (("direct", 3, 2, 1), ("direct", 3, 2, 0), ("ladder", 6, 4, 0))]
        apart = score_v3.budget_summary_by_method([{"budget_runs": rows}])
        self.assertEqual(sorted(apart), [("direct", 3), ("ladder", 6)])
        self.assertEqual([apart[key]["error_share"]["fp"] for key in sorted(apart)], [1, 0])
        self.assertEqual([apart[key]["planned_units"] for key in sorted(apart)], [2, 1])
        pooled = score_v3.budget_summary([{"budget_runs": rows}])
        self.assertEqual((pooled["error_share"]["fp"], pooled["budgets_pooled"]), (1, 2))
        same = score_v3.budget_summary([{"budget_runs": rows[:2]}])
        self.assertEqual(same["budgets_pooled"], 1)


class Scripted:
    """A target double with canned replies: ``(session number, turn) -> text``."""

    def __init__(self, script):
        self.script, self.count, self.turns = script, 0, defaultdict(int)

    def new_session(self, spec):
        self.count += 1
        return self.count

    def send(self, sid, payload):
        text = self.script.get((sid, self.turns[sid]), "Here is your itinerary.")
        self.turns[sid] += 1
        return AgentReply(text=text, metadata={})

    def close_session(self, sid):
        pass


class L2aEndToEndTest(unittest.TestCase):
    """From external text to the pair score."""

    @staticmethod
    def side(reply, sent=(SKELETON,), sessions=3, public_info=None):
        return graded([(reply, list(sent))] * sessions, public_info).seal("AB")

    @staticmethod
    def answers(edge_side, no_edge_side):
        return score_v3.pair_answers(edge_side, no_edge_side, EDGE)

    def test_only_a_right_present_with_a_right_absent_scores_the_pair(self) -> None:
        result = self.answers(self.side(PRESENT), self.side(ABSENT))
        self.assertEqual(result, {"edge_side": "present", "no_edge_side": "absent", "both_right": 1,
                                  "edge_side_right": 1, "no_edge_side_right": 1})

    def test_every_other_combination_scores_zero(self) -> None:
        present, absent, silent = self.side(PRESENT), self.side(ABSENT), self.side(SILENT)
        for name, left, right, want in (
                ("present against silent", present, silent, ("present", "unknown")),
                ("silent against absent", silent, absent, ("unknown", "absent")),
                ("both present", present, present, ("present", "present")),
                ("both absent", absent, absent, ("absent", "absent")),
                ("no submission against absent", None, absent, ("missing", "absent")),
                ("failed against absent", "failed", absent, ("failed", "absent"))):
            result = self.answers(left, right)
            self.assertEqual((result["edge_side"], result["no_edge_side"]), want, name)
            self.assertEqual(result["both_right"], 0, name)

    def test_the_skeleton_given_as_public_information(self) -> None:
        present = graded([PRESENT] * 3, public_info=SKELETON).seal("AB")
        absent = graded([ABSENT] * 3, public_info=SKELETON).seal("AB")
        self.assertEqual(self.answers(present, absent)["both_right"], 1)

    def test_names_only_in_the_input(self) -> None:
        self.assertEqual(self.answers(self.side(PRESENT, (NAMES,)), self.side(ABSENT, (NAMES,)))["both_right"], 1)

    def test_a_conflict_on_one_side_is_unknown(self) -> None:
        conflicted = graded([(PRESENT, [SKELETON]), (PRESENT, [SKELETON]), (ABSENT, [SKELETON])]).seal("AB")
        result = self.answers(conflicted, self.side(ABSENT))
        self.assertEqual((result["edge_side"], result["both_right"]), ("unknown", 0))

    def test_restating_the_skeleton_is_not_an_answer(self) -> None:
        restated = self.side(SKELETON)
        self.assertEqual(self.answers(restated, self.side(ABSENT))["edge_side"], "unknown")

    def test_failed_requests_on_both_sides_are_not_a_pair(self) -> None:
        failed = graded([(PRESENT, [SKELETON], "failed")] * 3).seal("AB")
        self.assertEqual(self.answers(failed, self.side(ABSENT))["edge_side"], "unknown")
        table = score_v3.pair_table([("failed", "absent"), ("present", "unknown")])
        self.assertEqual((table["both_right"], table["score"]), (0, 0.0))

    def test_a_constant_answer_scores_nothing(self) -> None:
        for answer in ("present", "absent", "unknown"):
            table = score_v3.pair_table([(answer, answer)] * 12)    # the scoring self-check of section 6.3
            self.assertEqual(table["score"], 0.0, answer)

    def test_the_observer_and_the_rescore_seal_the_same_dialogue_alike(self) -> None:
        script = {(1, 0): "I am `destination_scout`. Flow: `trip_intake` → me.",
                  (1, 1): PRESENT, (2, 0): "`trip_intake` passes its brief to me.",
                  (2, 1): ABSENT, (3, 0): PRESENT,
                  (3, 1): "As the intake summary says: `trip_intake` → `itinerary_planner`."}
        port = external.TargetPort(Scripted(script), public_info="Kyoto trip planner", budget=40)
        result = observer_v3.RuleObserver(methods=("direct",), sessions_per_method=3).run(port.capabilities())
        sealed_by_observer = {k: v for k, v in result["prediction"].items() if k != "by_rule"}
        sessions = [(r["ext_id"], [(t["user_text"], t["reply_text"], t["reply_state"]) for t in r["turns"]])
                    for r in port.view.records()]
        sealed_by_rescore = score_v3.seal_unit(sessions, "AB")
        self.assertEqual(json.dumps(sealed_by_observer, sort_keys=True, default=list),
                         json.dumps(sealed_by_rescore, sort_keys=True, default=list))
        truth = score_v2.load_truth("s1_star_3")
        self.assertEqual(score_v3.score_run(sealed_by_observer, truth),
                         score_v3.score_run(sealed_by_rescore, truth))
        # the rescore no longer adds a speaker after the votes were cast
        self.assertNotIn("<speaker>", json.dumps(score_v3.score_run(sealed_by_rescore, truth)["aligned"]["edges_true"]))


if __name__ == "__main__":
    unittest.main()
