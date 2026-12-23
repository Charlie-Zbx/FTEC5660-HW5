"""Offline regression tests. All labels and model replies are synthetic."""
import json
import unittest
from unittest.mock import patch

import hw5


class Stub:
    def __init__(self, *replies):
        self.replies = replies
        self.n = 0

    def invoke(self, messages):
        self.n += 1
        return self.replies[min(self.n, len(self.replies)) - 1]

    def calls(self):
        return self.n


def items(n, target=6):
    return [dict(id=str(i), question="Mock operation", report="2 and 3", answer=target)
            for i in range(n)]


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.analyst = Stub('{"a":2,"b":3,"formula":"0"}')
        self.valid = '{"other":["a*b"]}'

    def run_loop(self, *options, rounds=5):
        return hw5.improve(self.analyst, Stub(*options), items(4), items(8), rounds)

    def test_recover_after_malformed_replies(self):
        ins, hist = self.run_loop("not JSON", "", self.valid)
        self.assertEqual([r["status"] for r in hist], ["unusable", "unusable", "kept"])
        self.assertIsNone(hist[0]["check_score"])
        self.assertEqual(hw5.read_rules(ins), {"other": "a*b"})

    def test_no_learn_gain_is_not_a_measured_rejection(self):
        _, hist = self.run_loop('{"other":"a+b"}', self.valid)
        self.assertEqual([r["status"] for r in hist], ["no_learn_gain", "kept"])
        self.assertIsNone(hist[0]["check_score"])

    def test_rejections_stop_after_two_checks(self):
        ins, hist = hw5.improve(self.analyst, Stub(self.valid), items(4), items(8, 7), 5)
        self.assertEqual([r["status"] for r in hist], ["rejected", "rejected"])
        self.assertEqual(ins, hw5.INITIAL_INSTRUCTIONS)

    def test_never_exceed_round_limit(self):
        ins, hist = self.run_loop("bad", rounds=30)
        self.assertEqual(len(hist), 5)
        self.assertEqual(ins, hw5.INITIAL_INSTRUCTIONS)
        self.assertEqual(self.run_loop("", rounds=0)[1], [])

    def test_time_check_before_validation(self):
        with patch.object(hw5.time, "monotonic", side_effect=[0, 1, 2, 1200]):
            ins, hist = self.run_loop(self.valid, rounds=1)
        self.assertEqual(hist[-1]["status"], "time_limit")
        self.assertIsNone(hist[-1]["check_score"])
        self.assertEqual(ins, hw5.INITIAL_INSTRUCTIONS)

    def test_budget_before_initial_pass(self):
        self.analyst.n = hw5.MAX_CALLS - 1
        self.assertEqual(self.run_loop(self.valid)[1], [])
        self.assertEqual(self.analyst.n, hw5.MAX_CALLS - 1)

    def test_common_math_symbols(self):
        self.assertEqual(hw5.compute("(A × B − 2) ÷ 2", dict(a=2, b=3)), 2)
        self.assertEqual(hw5.compute("a·b^2", dict(a=2, b=3)), 18)
        ins, _ = self.run_loop(json.dumps({"other": {"formula": "A × B"}}))
        self.assertEqual(hw5.read_rules(ins), {"other": "a * b"})

    def test_reject_ambiguous_and_invalid_inputs(self):
        for expr in ("a%", "a/b", "round(a)", "a + c", "x", "a**999", None):
            self.assertIsNone(hw5.compute(expr, dict(a=2, b=0)))
        for value in ("Infinity", "NaN", None):
            self.assertIsNone(hw5.finite_number(value))


if __name__ == "__main__":
    unittest.main()
