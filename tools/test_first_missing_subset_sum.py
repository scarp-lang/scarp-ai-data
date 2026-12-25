from copy import deepcopy
from itertools import product
import json
import unittest

from check_first_missing_subset_sum import (
    DATASET, MAX, MIN, MUTATIONS, brute_gap, checked_values, expected_output,
    harness, mutated, systematic, validate_dataset,
)


class FirstMissingSubsetSumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(DATASET.read_text(encoding="utf-8"))

    def test_curated_files_remain_valid_candidates(self):
        inputs = validate_dataset(self.data)
        self.assertEqual(len(inputs), len(self.data["cases"]))
        self.assertGreaterEqual(len(inputs), 30)

    def test_canonical_i64_strings(self):
        self.assertEqual(checked_values([str(MIN), "0", str(MAX)]), (MIN, 0, MAX))
        self.assertEqual(checked_values([]), ())

    def test_input_decimals_are_not_coerced(self):
        for bad in (1, True, "+1", "-0", "01", "1 ", "١", "1.0", "1e0", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                checked_values([bad])
        for bad in ("9223372036854775808", "-9223372036854775809", "9" * 1500):
            with self.subTest(bad=bad[:25]), self.assertRaises(ValueError):
                checked_values([bad])
        with self.assertRaises(ValueError):
            checked_values("123")

    def test_length_must_win_over_sign_error(self):
        self.assertEqual(expected_output((0,) + (1,) * 64), "error length\n")
        self.assertEqual(expected_output((-1,) + (1,) * 64), "error length\n")
        self.assertEqual(expected_output((0,) + (1,) * 63), "error nonpositive\n")

    def test_sign_validation_cannot_be_short_circuited_by_known_gap(self):
        self.assertEqual(expected_output((5, MAX, 0)), "error nonpositive\n")
        self.assertEqual(expected_output((5, MAX, MIN)), "error nonpositive\n")

    def test_empty_and_early_gap(self):
        self.assertEqual(expected_output(()), "ok 1 0\n")
        self.assertEqual(expected_output((MAX, 2)), "ok 1 0\n")

    def test_equal_value_closes_the_gap(self):
        self.assertEqual(expected_output((4, 1, 2)), "ok 8 3\n")

    def test_separate_copies_extend_coverage_and_count(self):
        self.assertEqual(expected_output((4, 1, 2, 4)), "ok 12 4\n")
        self.assertEqual(expected_output((1,) * 64), "ok 65 64\n")

    def test_later_huge_items_do_not_fill_a_smaller_gap(self):
        self.assertEqual(expected_output((MAX, 2, 1, MAX - 1)), "ok 4 2\n")
        self.assertEqual(expected_output((6, 6, 1, 2, 2)), "ok 18 5\n")

    def test_bigint_prefix_and_64th_copy(self):
        seq = tuple(1 << k for k in range(63))
        self.assertEqual(expected_output(seq), f"ok {1 << 63} 63\n")
        self.assertEqual(expected_output((MAX,) + seq), f"ok {(1 << 64) - 1} 64\n")

    def test_exact_witness_matches_independent_reachable_bitset(self):
        for n in range(7):
            for xs in product((1, 2, 4, 7), repeat=n):
                gap, count = brute_gap(xs)
                result = expected_output(xs)
                self.assertEqual(result, f"ok {gap} {count}\n", xs)
                self.assertEqual(result, expected_output(xs[::-1]), xs)
                self.assertEqual(result, expected_output(xs[1:] + xs[:1]), xs)

    def test_bitset_guard_bounds_replay_memory(self):
        for invalid in ((0,), (-1,), (4097,)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                brute_gap(invalid)
        self.assertEqual(brute_gap((4096,)), (1, 0))

    def test_systematic_order_has_no_duplicate_or_curated_leak(self):
        known = validate_dataset(self.data)
        generated = systematic(known)
        self.assertEqual(generated, sorted(set(generated), key=lambda x: (len(x), x)))
        self.assertFalse(set(generated) & known)
        self.assertIn(70, {len(x) for x in generated})
        self.assertTrue(any(len(x) == 64 and MAX in x and x[0] != min(x) for x in generated))

    def test_harness_keeps_typed_empty_and_immutability_assertion(self):
        self.assertIn("[list: <integer>]", harness(()))
        self.assertIn(f"assert(original == [list: {MIN}, {MAX}]);", harness((MIN, MAX)))

    def test_reject_premature_validation_promotion(self):
        for key, value in (("license_status", "approved"), ("validation", {"status": "passed"})):
            d = deepcopy(self.data)
            d[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "pending"):
                validate_dataset(d)

    def test_reject_duplicate_id_or_duplicate_input(self):
        d = deepcopy(self.data)
        d["cases"][1]["id"] = d["cases"][0]["id"]
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_dataset(d)
        d["cases"][1]["id"] = "new-name"
        d["cases"][1]["arguments"] = deepcopy(d["cases"][0]["arguments"])
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_dataset(d)

    def test_reject_output_altered_even_with_valid_exit_status(self):
        d = deepcopy(self.data)
        d["cases"][0]["expected"]["stdout"] = "ok 0 0\n"
        with self.assertRaisesRegex(ValueError, "oracle mismatch"):
            validate_dataset(d)

    def test_reject_wrong_compiler_commit(self):
        d = deepcopy(self.data)
        d["compiler"]["commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "pin"):
            validate_dataset(d)

    def test_mutation_anchors_are_unique_and_change_the_source(self):
        src = self.data["reference"]
        names = set()
        sources = set()
        for name, before, after in MUTATIONS:
            bad = mutated(src, before, after)
            self.assertNotIn(name, names)
            self.assertNotIn(bad, sources)
            self.assertNotEqual(bad, src)
            names.add(name)
            sources.add(bad)
        with self.assertRaises(ValueError):
            mutated(src, "not a real anchor", "replacement")
        with self.assertRaises(ValueError):
            mutated(src, "bigint_from_integer", "replacement")


if __name__ == "__main__":
    unittest.main()
