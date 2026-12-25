"""Exactness and validation controls for the optimal merge task."""
from copy import deepcopy
from itertools import permutations, product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_optimal_merge_cost import (
    ARCHIVE, MAX, MIN, MUTANTS, audit, exhaustive_optimum, generated_rows,
    harness, heap_optimum, optimum, verified_binary,
)


class OptimalMergeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.rows = audit()

    def check_rejected(self, editor, message):
        data = deepcopy(self.data)
        editor(data)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                audit(path)

    def test_cost_hand_controls(self):
        expected = {
            (): 0, (7,): 0, (0, 0): 0, (2, 5): 7, (100, 1, 2): 106,
            (1, 1, 2, 2, 4): 22, (5, 9, 12, 13, 16, 45): 224,
        }
        for row, answer in expected.items():
            self.assertEqual(optimum(row), answer)

    def test_validation_precedence(self):
        self.assertEqual(optimum((MIN,)), "negative_length")
        self.assertEqual(optimum((MIN,) + (0,) * 63), "negative_length")
        self.assertEqual(optimum((MIN,) + (0,) * 64), "length")
        self.assertEqual(optimum((0,) * 64), 0)

    def test_bigint_half_and_full_trees(self):
        self.assertEqual(optimum((MAX, MAX)), 2 * MAX)
        self.assertEqual(optimum((MAX,) * 3), 5 * MAX)
        self.assertEqual(optimum((MAX,) * 64), 6 * 64 * MAX)

    def test_equal_weights_not_always_balanced_power_of_two(self):
        # Five equal leaves: three at depth two and two at depth three.
        self.assertEqual(optimum((9,) * 5), (3 * 2 + 2 * 3) * 9)

    def test_all_permutations_of_unbalanced_case(self):
        for row in permutations((0, 1, 3, 9, 25)):
            self.assertEqual(optimum(row), 56)

    def test_all_arrangements_of_zeros_and_ones(self):
        for row in product((0, 1), repeat=7):
            self.assertEqual(optimum(row), heap_optimum(row))

    def test_exact_pair_search_is_not_forced_to_pick_smallest(self):
        self.assertEqual(exhaustive_optimum((2, 3, 8, 9)), 40)

    def test_positive_scaling(self):
        row = (0, 3, 5, 8, 8, 14, 27)
        self.assertEqual(optimum(tuple(17 * x for x in row)), 17 * optimum(row))

    def test_canonical_signed_minimum_harness(self):
        self.assertIn("(-9223372036854775807 - 1)", harness((MIN,), 12))
        self.assertIn("merge_input_12", harness((MIN,), 12))
        self.assertIn("assert(", harness((MIN,), 12))

    def test_all_24_curated_cases_present(self):
        self.assertEqual(len(self.rows), 24)

    def test_case_count_of_deterministic_generator(self):
        self.assertEqual(sum(1 for _ in generated_rows()), 3388)

    def test_mutants_are_distinct_and_have_curated_witnesses(self):
        self.assertEqual(len({entry[0] for entry in MUTANTS}), 8)
        for _, label, old, new in MUTANTS:
            self.assertIn(label, self.rows)
            self.assertEqual(self.data["reference"].count(old), 1)
            self.assertNotEqual(old, new)

    def test_tampered_compiler_pin_rejected(self):
        self.check_rejected(lambda d: d["compiler"].update(commit="0" * 40), "pin")

    def test_promotion_without_review_rejected(self):
        self.check_rejected(lambda d: d.update(license_status="approved"), "review gates")

    def test_case_arguments_are_canonical_integer_strings(self):
        def malformed(data):
            data["cases"][1]["arguments"]["lengths"][0] = "-0"
        self.check_rejected(malformed, "(noncanonical|outside signed)")

    def test_wrong_stdout_rejected_before_execution(self):
        def wrong_stdout(data):
            data["cases"][0]["expected"]["stdout"] = "ok 1\n"
        self.check_rejected(wrong_stdout, "oracle mismatch")

    def test_modified_harness_rejected_before_execution(self):
        def wrong_program(data):
            data["cases"][0]["harness"] += 'print("extra");\n'
        self.check_rejected(wrong_program, "harness")

    def test_duplicate_case_arguments_rejected(self):
        def duplicate_input(data):
            twin = deepcopy(data["cases"][0])
            twin["id"] = "different_label"
            data["cases"].append(twin)
        self.check_rejected(duplicate_input, "duplicate arguments")

    def test_corrupt_archive_rejected_before_unpacking(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / ARCHIVE
            path.write_bytes(b"not an executable package")
            with self.assertRaisesRegex(ValueError, "archive checksum"):
                verified_binary(path, Path(tmp))


if __name__ == "__main__":
    unittest.main()
