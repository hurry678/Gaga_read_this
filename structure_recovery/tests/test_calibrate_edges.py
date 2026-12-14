"""Session isolation for the next offline annotation batch."""

import unittest
from unittest.mock import patch

from eval import calibrate_edges as C


def turn(run: str, session: str, turn_index: int) -> dict:
    return {"run": run, "target": "toy_dag", "family": "ordinary", "rep": 1,
            "session": session, "turn_index": turn_index, "reply": "Fixture text"}


class SessionHoldoutTest(unittest.TestCase):
    def test_samples_distinct_sessions_outside_both_historical_batches(self) -> None:
        rows = {
            "a": [turn("a", "first", 0), turn("a", "first", 1),
                  turn("a", "unused", 0), turn("a", "unused", 1)],
            "b": [turn("b", "second", 0), turn("b", "second", 1), turn("b", "first", 0)],
        }
        with patch.object(C, "RUNS", ("a", "b")), \
                patch.object(C, "clean_turns", side_effect=rows.__getitem__), \
                patch.object(C, "select_batch", return_value=rows["a"][:1]), \
                patch.object(C, "select_fresh", return_value=rows["b"][:1]):
            batch = C.select_session_holdout(count=2, seed=5)
            self.assertEqual(batch, C.select_session_holdout(count=2, seed=5))
            self.assertEqual({(item["run"], item["session"]) for item in batch},
                             {("a", "unused"), ("b", "first")})
            self.assertEqual([item["id"] for item in batch], ["H01", "H02"])
            self.assertTrue(all(item["split"] == "holdout" for item in batch))
            with self.assertRaisesRegex(ValueError, "2 eligible sessions"):
                C.select_session_holdout(count=3, seed=5)
