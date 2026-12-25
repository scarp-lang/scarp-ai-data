"""Independent contract checks for the weighted L1 candidate."""
import json
import unittest

from check_weighted_l1 import (
    CASES, FORMAT, MAX, MIN, MUTANTS, RECORD, build_rows, cost, output, systematic_inputs,
)


class WeightedL1Test(unittest.TestCase):
    def test_tie_gap_includes_interior(self):
        self.assertEqual(output([-10, 4], [3, 3]), "ok -10 4 42\n")

    def test_unbalanced_mass_selects_one_endpoint(self):
        self.assertEqual(output([-10, 4], [4, 3]), "ok -10 -10 42\n")
        self.assertEqual(output([-10, 4], [3, 4]), "ok 4 4 42\n")

    def test_duplicate_positions_and_zero_weights(self):
        self.assertEqual(output([10, 0, 0, 7], [4, 2, 2, 0]), "ok 0 10 40\n")
        self.assertEqual(output([MIN, MAX, 0], [0, 0, 5]), "ok 0 0 0\n")

    def test_error_precedence(self):
        self.assertEqual(output([0] * 65, [-1] * 66), "error shape\n")
        self.assertEqual(output([0] * 65, [-1] * 65), "error length\n")
        self.assertEqual(output([0, 1], [-1, 1]), "error negative_weight\n")
        self.assertEqual(output([], []), "error zero_weight\n")

    def test_wide_exact_result(self):
        expected = 2 * MAX * (MAX - MIN)
        self.assertGreater(expected, (1 << 127) - 1)
        self.assertEqual(output([MIN, MAX] * 2, [MAX] * 4), f"ok {MIN} {MAX} {expected}\n")

    def test_translation_and_scaling(self):
        baseline = output([-1, 2, 7], [3, 1, 2]).split()
        moved = output([99, 102, 107], [21, 7, 14]).split()
        self.assertEqual(int(moved[1]) - 100, int(baseline[1]))
        self.assertEqual(int(moved[2]) - 100, int(baseline[2]))
        self.assertEqual(int(moved[3]), 7 * int(baseline[3]))

    def test_record_and_mutants_are_pinned(self):
        record = json.loads(RECORD.read_text())
        self.assertEqual(record["compiler"], FORMAT)
        self.assertEqual(record["license_status"], "pending_review")
        self.assertEqual(record["validation"]["status"], "pending")
        self.assertEqual(record["cases"], build_rows())
        for old, new in MUTANTS:
            self.assertNotEqual(old, new)
            self.assertEqual(record["reference"].count(old), 1)

    def test_systematic_cases_are_unique_and_separate(self):
        rows = systematic_inputs()
        self.assertGreater(len(rows), 900)
        self.assertEqual(rows, sorted(set(rows)))
        self.assertFalse(set(rows) & {(tuple(xs), tuple(ws)) for xs, ws in CASES.values()})

    def test_objective_is_flat_then_strictly_increasing(self):
        xs, ws = [0, 9], [2, 2]
        self.assertEqual({cost(xs, ws, x) for x in range(10)}, {18})
        self.assertGreater(cost(xs, ws, -1), 18)
        self.assertGreater(cost(xs, ws, 10), 18)
