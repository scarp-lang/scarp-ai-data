"""Boundary, mutation-specification and independent enumeration controls."""
import itertools
import json
import random
import tempfile
import unittest
from pathlib import Path

from check_individual_lookup import MAX, MIN
from check_max_sum_increasing import DATA, MUTANTS, audit, harness, optimum, systematic


def enumerate_indices(values):
    if len(values) > 64:
        return "length"
    if not values:
        return "empty"
    witnesses = []
    for length in range(1, len(values)+1):
        for indices in itertools.combinations(range(len(values)), length):
            sequence = [values[i] for i in indices]
            if all(a < b for a, b in itertools.pairwise(sequence)):
                witnesses.append((sum(sequence), indices[-1]))
    best = max(score for score, _ in witnesses)
    ends = [end for score, end in witnesses if score == best]
    return best, len(ends), min(ends)


class MaxSumIncreasingTests(unittest.TestCase):
    def test_metadata_and_cases(self):
        self.assertEqual(len(audit()[1]), 30)

    def test_no_candidates(self):
        self.assertEqual(optimum(()), "empty")

    def test_oversize_precedes_work(self):
        self.assertEqual(optimum((MAX,)*65), "length")

    def test_minimum_singleton_is_not_zero(self):
        self.assertEqual(optimum((MIN,)), (MIN, 1, 0))

    def test_no_equal_transitions(self):
        self.assertEqual(optimum((MAX, MAX)), (MAX, 2, 0))

    def test_include_optional_zero_on_tie(self):
        self.assertEqual(optimum((0, 10)), (10, 2, 1))

    def test_distinct_zero_choices_are_distinct_indices(self):
        self.assertEqual(optimum((0, 0, 4)), (4, 3, 2))

    def test_score_is_not_length(self):
        self.assertEqual(optimum((100, 1, 2, 3, 4)), (100, 1, 0))

    def test_tie_across_different_lengths(self):
        self.assertEqual(optimum((8, 9, 2, 7, 8)), (17, 2, 1))

    def test_two_group_dimensions_multiply(self):
        self.assertEqual(optimum((0, 1, 1, 2, 2, 3)), (6, 8, 5))

    def test_later_score_replaces_earlier_count(self):
        self.assertEqual(optimum((1, 1, 2)), (3, 2, 2))

    def test_earliest_end_not_last(self):
        self.assertEqual(optimum((1, 7, 12, 0)), (20, 1, 2))

    def test_skip_negative_and_keep_zero_choice(self):
        self.assertEqual(optimum((MIN, 0, MAX)), (MAX, 2, 2))

    def test_exact_large_sum(self):
        values = tuple(range(MAX-63, MAX+1))
        self.assertEqual(optimum(values), (sum(values), 1, 63))

    def test_cap_group_combinatorics(self):
        values = (0,) + tuple(i for i in range(1, 22) for _ in range(3))
        self.assertEqual(optimum(values), (231, 2 * 3**21, 61))

    def test_all_negative_repeated_best(self):
        self.assertEqual(optimum((-7, -2, -5, -2)), (-2, 2, 1))

    def test_zero_cap(self):
        self.assertEqual(optimum((0,) * 64), (0, 64, 0))

    def test_exact_boundary_literals(self):
        self.assertIn("(-9223372036854775807 - 1)", harness((MIN, MAX)))
        self.assertIn(str(MAX), harness((MIN, MAX)))
        self.assertIn("assert(original == [list:", harness(()))

    def test_enumerated_small_inputs(self):
        rows = [row for n in range(7)
                for row in itertools.product((-3, -1, 0, 2), repeat=n)]
        rng = random.Random(555225)
        rows += [tuple(rng.choice((MIN, -1, 0, 1, MAX)) for _ in range(n))
                 for n in range(7, 13) for _ in range(12)]
        for row in rows:
            self.assertEqual(optimum(row), enumerate_indices(row), row)

    def test_systematic_inputs_are_unique(self):
        rows = list(systematic())
        self.assertEqual(len(rows), len(set(rows)))
        self.assertTrue(any(len(row) == 65 for row in rows))
        self.assertTrue(any(MIN in row and MAX in row for row in rows))

    def test_mutations_target_unique_fragments_and_real_labels(self):
        data, labels, _ = audit()
        self.assertEqual(len({name for name, _, _, _ in MUTANTS}), len(MUTANTS))
        for name, label, original, altered in MUTANTS:
            self.assertIn(label, labels)
            self.assertNotEqual(original, altered)
            self.assertEqual(data["reference"].count(original), 1, name)

    def test_review_scope_cannot_be_promoted(self):
        data = json.loads(DATA.read_text())
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "promoted.json"
            data["license_status"] = "approved"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "review gates"):
                audit(path)

    def test_corrupted_count_and_harness_rejected(self):
        data = json.loads(DATA.read_text())
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "invalid.json"
            data["cases"][1]["expected"]["stdout"] = "ok 0 2 0\n"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "oracle agreement"):
                audit(path)
            data["cases"][1]["harness"] = "print(0);\n"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "exact harness"):
                audit(path)


if __name__ == "__main__":
    unittest.main()
