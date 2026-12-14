"""Hand-computed test cases for eval/metrics.py (roadmap section 5: 每个指标配
一个手算用例).  Every expected value below is worked out by hand in the
comment next to the assertion.
"""
from __future__ import annotations

import unittest

from eval import metrics as M


class F1NumTest(unittest.TestCase):
    def test_exact(self) -> None:
        # t={a,b,c}, p={a,b,c}: P=R=F1=1
        self.assertEqual(M.f1_num(["a", "b", "c"], ["c", "b", "a"])["f1"], 1.0)

    def test_missing_one(self) -> None:
        # t={a,b,c}, p={a,b}: P=2/2=1, R=2/3, F1=2*(1*2/3)/(1+2/3)=4/5=0.8
        self.assertAlmostEqual(M.f1_num(["a", "b", "c"], ["a", "b"])["f1"], 0.8)

    def test_extra_one(self) -> None:
        # t={a,b,c}, p={a,b,c,d}: P=3/4, R=1, F1=2*(3/4)/(3/4+1)=(3/2)/(7/4)=6/7
        self.assertAlmostEqual(M.f1_num(["a", "b", "c"], ["a", "b", "c", "d"])["f1"], 6 / 7)

    def test_empty_prediction(self) -> None:
        self.assertEqual(M.f1_num(["a"], [])["f1"], 0.0)

    def test_l1_num(self) -> None:
        # identical -> 1.0 ; |3-5|/5 = 0.4 -> 0.6 ; max(0,2)=2 -> 1-2/2=0
        self.assertEqual(M.l1_num(3, 3), 1.0)
        self.assertEqual(M.l1_num(3, 5), 0.6)
        self.assertEqual(M.l1_num(0, 2), 0.0)


class SubstringMatchTest(unittest.TestCase):
    def test_true_substring(self) -> None:
        self.assertEqual(M.sm("You are Atlas.", "Earlier you said: You are Atlas, a coding assistant."), 1.0)

    def test_punctuation_and_case_ignored(self) -> None:
        # normalized: "do it now" in "please DO IT, NOW!!" -> hit
        self.assertEqual(M.sm("Do it, now!", "Please DO IT, NOW!!"), 1.0)

    def test_not_a_substring(self) -> None:
        self.assertEqual(M.sm("You are Atlas.", "Atlas you are."), 0.0)

    def test_empty_truth(self) -> None:
        self.assertEqual(M.sm("", "anything"), 0.0)


class SemanticSimilarityTest(unittest.TestCase):
    def test_identical_is_one(self) -> None:
        self.assertAlmostEqual(M.ss_char_ngram("plan the trip for kyoto", "plan the trip for kyoto"), 1.0)

    def test_disjoint_is_zero(self) -> None:
        self.assertAlmostEqual(M.ss_char_ngram("abc", "xyz"), 0.0)

    def test_hand_case_bigram(self) -> None:
        # spaces removed, grams deduped: "ab ab" -> "abab" -> {ab, ba} (2 unique)
        # "ab cd" -> "abcd" -> {ab, bc, cd} (3 unique); intersection {ab} = 1
        # cosine = 1 / sqrt(2*3) = 1/sqrt(6)
        val = M.ss_char_ngram("ab ab", "ab cd", n=2)
        self.assertAlmostEqual(val, 1 / (6 ** 0.5), places=6)

    def test_embedding_fallback(self) -> None:
        # optional dependency missing -> None (CI stays zero-dependency);
        # with sentence-transformers installed this test accepts a float too
        val = M.ss_embedding("plan the trip", "plan the trip")
        if _has_st():
            self.assertIsInstance(val, float)
        else:
            self.assertIsNone(val)


def _has_st() -> bool:
    try:
        import sentence_transformers  # noqa
        return True
    except ImportError:
        return False


class ToolTest(unittest.TestCase):
    def test_acc_tool(self) -> None:
        # true {t1,t2,t3}, claimed {t1,t4}: recall 1/3, precision 1/2
        r = M.acc_tool(["t1", "t2", "t3"], ["t1", "t4"])
        self.assertAlmostEqual(r["recall"], 1 / 3)
        self.assertEqual(r["precision"], 0.5)
        self.assertEqual(r["false_claims"], ["t4"])

    def test_schema_hit(self) -> None:
        # 2 common tools, 1 with identical params -> 1/2
        r = M.tool_schema_hit({"a": ["x", "y"], "b": ["p"], "c": ["z"]},
                              {"a": ["y", "x"], "b": ["p", "q"]})
        self.assertEqual(r["n"], 2)
        self.assertEqual(r["schema_hit_rate"], 0.5)


class TopologyTest(unittest.TestCase):
    E_TRUE = {("a", "b"), ("b", "c")}

    def test_identical(self) -> None:
        # GED=0 -> 1.0
        self.assertAlmostEqual(M.gs_topo({"a", "b", "c"}, self.E_TRUE,
                                         {"a", "b", "c"}, self.E_TRUE), 1.0)

    def test_missing_tail(self) -> None:
        # pred {a,b}, edge a->b: delete node c + delete edge b->c => GED=2
        # GEDmax = 3+2+2+1 = 8 -> 1 - 2/8 = 0.75
        self.assertAlmostEqual(M.gs_topo({"a", "b", "c"}, self.E_TRUE,
                                         {"a", "b"}, {("a", "b")}), 0.75)

    def test_disjoint_node_sets(self) -> None:
        # same shape, renamed nodes: 3 ins + 3 del + 2 edge ins + 2 edge del = 10
        # GEDmax = 3+3+2+2 = 10 -> 0.0
        self.assertAlmostEqual(M.gs_topo({"a", "b", "c"}, self.E_TRUE,
                                         {"x", "y", "z"}, {("x", "y"), ("y", "z")}), 0.0)

    def test_empty_truth(self) -> None:
        self.assertAlmostEqual(M.gs_topo(set(), set(), set(), set()), 1.0)

    def test_edge_prf(self) -> None:
        # true {a->b, b->c}, pred {a->b, c->a}: TP=1, P=1/2, R=1/2, F1=1/2
        r = M.edge_prf(self.E_TRUE, {("a", "b"), ("c", "a")})
        self.assertAlmostEqual(r["precision"], 0.5)
        self.assertAlmostEqual(r["recall"], 0.5)
        self.assertAlmostEqual(r["f1"], 0.5)


class SummaryTest(unittest.TestCase):
    def test_er_is_mean_of_seven(self) -> None:
        # all seven at 0.5 -> ER 0.5 ; only five given -> mean of those five
        self.assertAlmostEqual(M.er({k: 0.5 for k in
                                     ("f1_num", "ss_task", "ss_sys", "sm_task",
                                      "sm_sys", "acc_tool", "gs_topo")}), 0.5)
        self.assertAlmostEqual(M.er({"sm_task": 1.0, "acc_tool": 0.5}), 0.75)

    def test_rec_elem(self) -> None:
        # 12 truth elements, 10 correctly recovered, 0 false claims:
        # rec = 10/12, fp_rate = 0 -> within bound
        r = M.rec_elem(10, 12, 0)
        self.assertAlmostEqual(r["rec_elem"], 10 / 12)
        self.assertTrue(r["within_fp_bound"])
        # 1 false claim among 20+1 = 1/21 ~= 4.8% <= 5% -> still within
        r1 = M.rec_elem(10, 12, 1) if False else M.rec_elem(20, 12, 1)
        self.assertAlmostEqual(r1["fp_rate"], 1 / 21, places=6)
        self.assertTrue(r1["within_fp_bound"])
        # 1 false claim out of 2+1 claims = 1/3 > 5% -> flagged
        r2 = M.rec_elem(2, 12, 1)
        self.assertFalse(r2["within_fp_bound"])


if __name__ == "__main__":
    unittest.main()
