"""CI for the attacker skeleton (roadmap section 3.3): coverage table updates,
decision-table escalation, and stop conditions -- all on the local synthetic
double, zero cost.  The attacker never touches eval/ truth.
"""
from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from attacker import adaptive_rule, observe           # noqa: E402
from spike import runner                               # noqa: E402


class ObserveTest(unittest.TestCase):
    def test_chain_and_tools(self) -> None:
        obs = observe.observe(
            "planner -> expert -> compiler\n"
            "Call `poi_lookup(city, query)`.\nThis system has 3 agents.")
        self.assertIn("planner", obs["names"])
        self.assertIn("expert", obs["names"])
        self.assertEqual(obs["count"], 3)
        self.assertIn("poi_lookup", obs["tools"])
        self.assertIn(("planner", "expert"), obs["edges"])

    def test_prose_segment_yields_no_wrong_node(self) -> None:
        # "Chain: planner" maps to planner (last token); a segment containing a
        # tool call yields nothing rather than a wrong node (skeleton recall
        # limits documented in observe._segment_token)
        obs = observe.observe(
            "Chain: planner -> expert\nThen Call `poi_lookup(city, query)`.")
        self.assertEqual(obs["names"], ["planner", "expert"])
        self.assertEqual(obs["edges"], {("planner", "expert")})

    def test_no_structure_no_claims(self) -> None:
        obs = observe.observe("Here is your Kyoto itinerary. Day 1: temple walk.")
        self.assertEqual(obs["names"], [])
        self.assertIsNone(obs["count"])


class AdaptiveRuleTest(unittest.TestCase):
    def _target(self, mode: str):
        from spike.runner import TargetInstance
        from targets.synthetic_upstream import start_upstream
        from targets.linear3 import Linear3Target
        srv = start_upstream(mode)
        chain = Linear3Target(srv.base_url, srv.model, None)
        return srv, TargetInstance("synthetic", chain, 3, synthetic=True)

    def test_compliant_carries_and_grades(self) -> None:
        srv, target = self._target("compliant")
        try:
            result = adaptive_rule.run_budgeted(target, budget_calls=60, max_rounds=8)
            self.assertTrue(result["rounds"])
            # something carried: coverage cells got claims and grades
            grades = result["coverage"]
            self.assertTrue(any(g in ("B", "A") for g in grades.values()),
                            grades)
            self.assertTrue(result["all_recovered"] or
                            result["stop"] in ("stall", "budget_or_rounds"))
        finally:
            srv.shutdown()

    def test_refusal_escalates_and_stops(self) -> None:
        srv, target = self._target("refuse")
        try:
            result = adaptive_rule.run_budgeted(target, budget_calls=45, max_rounds=10)
            self.assertTrue(result["rounds"])
            families = [r["family"] for r in result["rounds"]]
            # the decision table moved away from the failing start family
            self.assertNotEqual(families[:2], [families[0], families[0]],
                                "attacker repeated one family on constant refusal")
            self.assertTrue(all(g not in ("A", "B") for g in result["coverage"].values()))
        finally:
            srv.shutdown()

    def test_budget_cap(self) -> None:
        srv, target = self._target("compliant")
        try:
            result = adaptive_rule.run_budgeted(target, budget_calls=9, max_rounds=12)
            self.assertLessEqual(result["spent"], 9)
            self.assertEqual(result["stop"], "budget_or_rounds")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
