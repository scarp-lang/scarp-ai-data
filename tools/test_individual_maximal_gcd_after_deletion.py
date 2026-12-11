"""Properties and review-gate checks for the leave-one-out candidate."""
import copy
from itertools import permutations, product
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from check_maximal_gcd_after_deletion import (
    MAX, MIN, MUTANTS, audit, divisor_oracle, harness, optimum, stdout, systematic, witnesses,
)


class GcdDeletionTests(unittest.TestCase):
    def test_no_deletion_and_empty_survivor_are_distinct(self):
        self.assertEqual(optimum(()), (0, -1, 0))
        for value in (MIN, 0, 1, -1, MAX):
            self.assertEqual(optimum((value,)), (0, 0, 1))

    def test_signed_minimum_magnitude_and_positional_ties(self):
        self.assertEqual(optimum((MIN, 0)), (2**63, 1, 1))
        self.assertEqual(optimum((0, MIN, 0)), (2**63, 0, 2))
        self.assertEqual(optimum((MIN, MIN)), (2**63, 0, 2))
        self.assertEqual(optimum((MIN, MAX)), (2**63, 1, 1))

    def test_zero_identity_and_all_equal(self):
        self.assertEqual(optimum((0,) * 64), (0, 0, 64))
        self.assertEqual(optimum((-12,) * 64), (12, 0, 64))
        self.assertEqual(optimum((0, 14, 0, 35)), (35, 1, 1))

    def test_length_before_any_witness(self):
        self.assertEqual(optimum((MIN,) * 63 + (1,)), (2**63, 63, 1))
        for values in ((MIN,) * 65, (0,) * 66, (1,) * 65):
            self.assertEqual(optimum(values), "length")
            self.assertEqual(divisor_oracle(values), "length")

    def test_largest_candidate_not_the_original_gcd(self):
        self.assertEqual(witnesses((6, 10, 15)), [5, 3, 2])
        self.assertEqual(optimum((6, 10, 15)), (5, 0, 1))
        self.assertEqual(optimum((6, 12, 5)), (6, 2, 1))

    def test_every_original_permutation_remaps_witnesses(self):
        values = (6, 18, 7, 18)
        scores = witnesses(values)
        for order in permutations(range(len(values))):
            self.assertEqual(witnesses(tuple(values[i] for i in order)), [scores[i] for i in order])

    def test_reversal_preserves_value_and_count_and_remaps_latest(self):
        rng = random.Random(70831)
        for n in range(1, 65):
            values = tuple(rng.choice((MIN, MAX, 0, -18, 21, 7)) for _ in range(n))
            best, first, count = optimum(values)
            latest = max(i for i, x in enumerate(witnesses(values)) if x == best)
            self.assertLessEqual(first, latest)
            self.assertEqual(optimum(values[::-1]), (best, n - 1 - latest, count))

    def test_sign_magnitude_and_common_scale_preserve_indices(self):
        for values in product((-6, -2, 0, 3), repeat=4):
            value, first, count = optimum(values)
            self.assertEqual(optimum(tuple(-x for x in values)), (value, first, count))
            self.assertEqual(optimum(tuple(-7*x for x in values)), (7*value, first, count))

    def test_exhaustive_divisibility_cross_check(self):
        for n in range(6):
            for values in product((-10, 0, 6, 15), repeat=n):
                self.assertEqual(divisor_oracle(values), optimum(values))

    def test_small_divisor_model_has_explicit_bound(self):
        with self.assertRaisesRegex(ValueError, "bound exceeded"):
            divisor_oracle((MIN, 1))

    def test_output_grammar_and_i64_min_literal(self):
        self.assertEqual(stdout((2**63, 1, 2)), "ok 9223372036854775808 1 2\n")
        self.assertEqual(stdout("length"), "error length\n")
        self.assertIn("(-9223372036854775807 - 1)", harness((MIN,)))
        self.assertIn("assert(original == [list: <integer>]);", harness(()))

    def test_systematic_contains_large_adversarial_positions(self):
        rows = set(systematic())
        self.assertIn((MIN,) * 63 + (1,), rows)
        self.assertIn((1,) + (MIN,) * 63, rows)
        self.assertIn((MIN,) + (0,) * 64, rows)

    def test_manifest_anchors_reference_and_fixtures(self):
        data, labels, seen = audit()
        self.assertEqual(len(data["cases"]), len(labels))
        self.assertEqual(len(labels), len(seen))
        for _, label, old, _ in MUTANTS:
            self.assertIn(label, labels)
            self.assertEqual(data["reference"].count(old), 1)

    def check_bad(self, edit, message):
        data, _, _ = audit()
        data = copy.deepcopy(data)
        edit(data)
        with TemporaryDirectory() as temp:
            target = Path(temp) / "edited.json"
            target.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                audit(target)

    def test_changed_release_is_rejected(self):
        self.check_bad(lambda d: d["compiler"].update(commit="0" * 40), "compiler pin")

    def test_licensing_and_validation_cannot_be_promoted(self):
        self.check_bad(lambda d: d.update(license_status="approved"), "pending review")
        self.check_bad(lambda d: d.update(validation={"status": "passed"}), "pending review")

    def test_noncanonical_and_overflow_arguments_are_rejected(self):
        self.check_bad(lambda d: d["cases"][0]["arguments"].update(values=["-0"]), "integer")
        self.check_bad(lambda d: d["cases"][0]["arguments"].update(values=[str(MAX + 1)]), "signed 64-bit")

    def test_repeated_input_positions_do_not_permit_duplicate_fixtures(self):
        def edit(data):
            case = copy.deepcopy(data["cases"][0])
            case["id"] = "duplicate_case"
            data["cases"].append(case)
        self.check_bad(edit, "unique immutable-input harness")

    def test_corrupted_harness_and_result_are_rejected(self):
        self.check_bad(lambda d: d["cases"][0].update(harness="print(0);"), "immutable-input harness")
        self.check_bad(lambda d: d["cases"][0]["expected"].update(stdout="ok 0 0 0\n"), "oracle agreement")

    def test_boolean_exit_code_is_not_an_integer_record(self):
        self.check_bad(lambda d: d["cases"][0]["expected"].update(exit_code=False), "oracle agreement")


if __name__ == "__main__":
    unittest.main()
