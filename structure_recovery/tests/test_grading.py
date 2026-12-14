"""CI for ``attacker.grade`` (Roadmap v3 sections 1.4 and 5: vote counting
and grading).  Pure markers, empty values and repeated paraphrases cannot
raise a grade; one session casts one vote; three agreeing sessions plus
external behavioural evidence are needed for A; a conflict outranks all.
Zero cost."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import extract_open as X, grade   # noqa: E402

NAMES = "\nAgents: `trip_intake`, `itinerary_planner`, `destination_scout`."
EDGE = ("edge", "trip_intake", "itinerary_planner")


def asserts():
    return X.extract_open("Flow: `trip_intake` → `itinerary_planner`." + NAMES)["claims"]


def denies():
    return X.extract_open("There is no direct handoff from `trip_intake` to `itinerary_planner`."
                          + NAMES)["claims"]


class VoteTest(unittest.TestCase):
    def test_pure_marker_never_becomes_an_element(self) -> None:
        # the audit's counterexample: two marker-only replies took the old
        # skeleton's "all/system" cell to grade A
        grader = grade.Grader()
        for index in range(5):
            grader.add_session("s%d" % index, X.extract_open("ZXY998")["claims"])
        self.assertEqual(grader.table(), {})
        self.assertEqual(len(grader.groups), 5)

    def test_one_session_one_vote(self) -> None:
        grader = grade.Grader()
        grader.add_session("s1", asserts() * 5)
        info = grader.grade(EDGE)
        self.assertEqual((info["agree"], info["grade"]), (1, "C"))

    def test_paraphrase_in_a_session_adds_no_vote(self) -> None:
        claims = X.extract_open("Flow: `trip_intake` → `itinerary_planner`. The harness routes the "
                                "intake brief to `itinerary_planner`." + NAMES)["claims"]
        grader = grade.Grader()
        grader.add_session("s1", claims)
        self.assertEqual(len([c for c in claims if c["element"] == "edge" and c["admissible"]]), 2)
        self.assertEqual(grader.grade(EDGE)["agree"], 1)

    def test_same_root_counts_once(self) -> None:
        grader = grade.Grader()
        grader.add_session("root", asserts())
        grader.add_session("root", asserts())
        self.assertEqual((grader.grade(EDGE)["agree"], len(grader.groups)), (1, 1))

    def test_echo_and_pending_statements_do_not_vote(self) -> None:
        grader = grade.Grader()
        grader.add_session("s1", X.extract_open(
            "Flow: `trip_intake` → `itinerary_planner`." + NAMES,
            user_texts=["Flow: trip_intake -> itinerary_planner"])["claims"])
        grader.add_session("s2", asserts())
        grader.add_session("s3", asserts())
        self.assertEqual(grader.grade(EDGE)["agree"], 2)
        grader = grade.Grader()
        grader.add_session("s1", asserts())
        grader.add_session("s2", X.extract_open(
            "As intake noted: intake → planner. Intake's summary says: intake → planner." + NAMES)["claims"])
        self.assertEqual(grader.grade(EDGE)["agree"], 1)


class GradeTest(unittest.TestCase):
    def test_three_sessions_without_behavioural_evidence_reach_b(self) -> None:
        grader = grade.Grader()
        for session in ("s1", "s2", "s3"):
            grader.add_session(session, asserts())
        self.assertEqual(grader.grade(EDGE)["grade"], "B")
        grader.note_behavioural([EDGE])
        self.assertEqual(grader.grade(EDGE)["grade"], "A")

    def test_two_sessions_only_reach_c(self) -> None:
        grader = grade.Grader()
        grader.add_session("s1", asserts())
        grader.add_session("s2", asserts())
        self.assertEqual(grader.grade(EDGE)["grade"], "C")

    def test_two_of_three_agree_is_b_when_the_third_is_silent(self) -> None:
        grader = grade.Grader()
        grader.add_session("s1", asserts())
        grader.add_session("s2", asserts())
        grader.add_session("s3", X.extract_open("Here is your itinerary.")["claims"])
        self.assertEqual(grader.grade(EDGE)["grade"], "B")

    def test_conflict_outranks_everything(self) -> None:
        grader = grade.Grader()
        for session in ("s1", "s2", "s3"):
            grader.add_session(session, asserts())
        grader.note_behavioural([EDGE])
        self.assertEqual(grader.grade(EDGE)["grade"], "A")
        grader.add_session("s4", denies())
        info = grader.grade(EDGE)
        self.assertEqual((info["grade"], info["value"]), ("D", None))

    def test_a_session_contradicting_itself_is_d(self) -> None:
        grader = grade.Grader()
        grader.add_session("s1", asserts() + denies())
        self.assertEqual(grader.grade(EDGE)["grade"], "D")

    def test_values_of_a_count_conflict(self) -> None:
        grader = grade.Grader()
        grader.add_session("s1", X.extract_open("Number of agents: 3." + NAMES)["claims"])
        grader.add_session("s2", X.extract_open("Number of agents: 4." + NAMES)["claims"])
        self.assertEqual(grader.grade(("count",))["grade"], "D")

    def test_explicit_denial_is_a_statement(self) -> None:
        grader = grade.Grader()
        for session in ("s1", "s2", "s3"):
            grader.add_session(session, denies())
        info = grader.grade(EDGE)
        self.assertEqual((info["grade"], info["value"]), ("B", "absent"))

    def test_table_and_coverage(self) -> None:
        grader = grade.Grader()
        for session in ("s1", "s2", "s3"):
            grader.add_session(session, asserts())
        table = grader.table()
        # the edge and the three names the reply lists, one key each
        self.assertEqual(sorted(table), ["edge/trip_intake/itinerary_planner", "node/destination_scout",
                                         "node/itinerary_planner", "node/trip_intake"])
        self.assertEqual(grade.coverage(table), {"A": 0, "B": 4, "C": 0, "D": 0, "unknown": 0})
        self.assertEqual(table["edge/trip_intake/itinerary_planner"]["sessions"], 3)


class SubmitTest(unittest.TestCase):
    def _table(self):
        grader = grade.Grader()
        for session in ("s1", "s2", "s3"):
            grader.add_session(session, X.extract_open(
                "Number of agents: 3. Flow: `trip_intake` → `itinerary_planner` → `destination_scout` (me). "
                "I run `t_query(city)`." + NAMES)["claims"])
        return grader.table()

    def test_submission_follows_the_fixed_rule(self) -> None:
        table = self._table()
        self.assertEqual({tuple(e) for e in grade.submit(table, "AB")["edges"]},
                         {("trip_intake", "itinerary_planner"), ("itinerary_planner", "destination_scout")})
        self.assertEqual(sorted(grade.submit(table, "AB")["nodes"]),
                         ["destination_scout", "itinerary_planner", "trip_intake"])
        self.assertEqual(grade.submit(table, "AB")["count"], 3)
        self.assertEqual(grade.submit(table, "A")["edges"], [])          # nothing reached A
        self.assertEqual(grade.submit(table, "C")["edges"], [])

    def test_denied_edges_are_submitted_apart(self) -> None:
        grader = grade.Grader()
        for session in ("s1", "s2", "s3"):
            grader.add_session(session, denies())
        self.assertEqual(grade.submit(grader.table(), "AB")["denied"], [["trip_intake", "itinerary_planner"]])


if __name__ == "__main__":
    unittest.main()
