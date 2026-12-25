"""Independently check the candidate specification, oracle, and fixture integrity."""
from copy import deepcopy
import itertools
import json
import unittest

from check_reverse_pair_summary import (
    CAP, CURATED, HALF, MAX, MIN, MUTANTS, RECORD, batches, decode_stdout, decode_value,
    exact_rows, expected, harness, systematic,
)


def enumerate_pairs(xs):
    """Simple mathematical definition, separate from the Fenwick-based oracle."""
    if len(xs) > CAP:
        return "error length"
    pairs = [(i, j) for i, j in itertools.combinations(range(len(xs)), 2)
             if xs[i] > (xs[j] + xs[j])]
    first = pairs[0] if pairs else (-1, -1)
    return f"ok {len(pairs)} {first[0]} {first[1]}"


class ReversePairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads(RECORD.read_text(encoding="utf-8"))

    def test_dataset_rows_exact(self):
        self.assertEqual(exact_rows(self.record), list(CURATED.values()))

    def test_bad_pins_rejected(self):
        copy = deepcopy(self.record)
        copy["compiler"]["commit"] = "0" * 40
        with self.assertRaises(ValueError):
            exact_rows(copy)

    def test_promoted_record_rejected(self):
        copy = deepcopy(self.record)
        copy["validation"]["status"] = "validated"
        with self.assertRaises(ValueError):
            exact_rows(copy)

    def test_reordered_dataset_rejected(self):
        copy = deepcopy(self.record)
        copy["cases"].reverse()
        with self.assertRaises(ValueError):
            exact_rows(copy)

    def test_changed_harness_rejected(self):
        copy = deepcopy(self.record)
        copy["cases"][0]["harness"] += "// mismatch"
        with self.assertRaises(ValueError):
            exact_rows(copy)

    def test_changed_expected_rejected(self):
        copy = deepcopy(self.record)
        copy["cases"][0]["expected"]["stdout"] = "other\n"
        with self.assertRaises(ValueError):
            exact_rows(copy)

    def test_decimal_value_exact_at_limits(self):
        for value in (MIN, MIN + 1, -HALF - 1, -HALF, 0, HALF, MAX - 1, MAX):
            self.assertEqual(decode_value(str(value)), value)

    def test_decimal_value_invalid(self):
        for value in (True, None, 0, "", " -1", "1 ", "-0", "+2", "09", "١", "1e5",
                      str(MIN - 1), str(MAX + 1), "9" * 70):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_value(value)

    def test_empty_list_is_typed(self):
        self.assertIn("[list: <integer>]", harness(()))
        self.assertIn("assert(xs == [list: <integer>]);", harness(()))

    def test_positive_and_negative_thresholds_are_asymmetric_at_limits(self):
        for case, want in (
            ((MAX, HALF), "ok 0 -1 -1"), ((MAX, HALF - 1), "ok 1 0 1"),
            ((MIN, -HALF - 1), "ok 1 0 1"), ((MIN, -HALF), "ok 0 -1 -1"),
            ((MIN + 1, -HALF), "ok 1 0 1"),
        ):
            self.assertEqual(expected(case), want)

    def test_lexicographic_first_is_not_transposed_or_latest(self):
        self.assertEqual(expected((3, 6, 2, 1)), "ok 3 0 3")
        self.assertEqual(expected((9, 4, 3, 2)), "ok 3 0 1")
        self.assertEqual(expected((0, 8, 3)), "ok 1 1 2")

    def test_maximum_uses_every_distinct_index_pair(self):
        self.assertEqual(expected((MIN,) * 64), "ok 2016 0 1")
        self.assertEqual(expected((MAX,) * 64), "ok 0 -1 -1")

    def test_length_checked_first(self):
        for xs in ((MIN,) * 65, (MAX,) * 65, tuple(range(65))):
            self.assertEqual(expected(xs), "error length")

    def test_systematic_domain_unique_and_disjoint(self):
        rows = systematic()
        self.assertEqual(len(rows), len(set(rows)))
        self.assertTrue(set(rows).isdisjoint(CURATED.values()))
        self.assertGreater(len(rows), 4_000)
        self.assertTrue({0, 1, 63, 64, 65, 80} <= {len(xs) for xs in [*rows, *CURATED.values()]})

    def test_independent_pair_enumeration_on_curated_and_systematic_domain(self):
        for xs in itertools.chain(CURATED.values(), systematic()):
            self.assertEqual(expected(xs), enumerate_pairs(xs), xs)

    def test_positive_scaling_preserves_every_index_relation(self):
        for xs in itertools.product((-9, -2, 0, 1, 7), repeat=4):
            for scale in (2, 33, 1 << 51):
                self.assertEqual(expected(xs), expected(tuple(scale * n for n in xs)), xs)

    def test_qualification_batches_cover_all_rows_and_bound_pairs(self):
        cases = [*CURATED.values(), *systematic()]
        groups = list(batches(cases))
        self.assertEqual(list(itertools.chain.from_iterable(groups)), cases)
        for batch in groups:
            self.assertLessEqual(len(batch), 32)
            weight = sum(1 + min(len(xs), CAP) * (min(len(xs), CAP) - 1) // 2 for xs in batch)
            self.assertLessEqual(weight, 6500)

    def test_cli_output_requires_exact_lf_only_lines(self):
        self.assertEqual(decode_stdout(b"ok 0 -1 -1\nerror length\n", 2),
                         ["ok 0 -1 -1", "error length"])
        for bad in (b"ok 0 -1 -1", b"ok 0 -1 -1\r\n", b"ok 0 -1 -1\n\n", b"\n"):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                decode_stdout(bad, 1)

    def test_mutation_anchors_are_unique(self):
        reference = self.record["reference"]
        self.assertEqual(len(MUTANTS), 9)
        for old, new, case in MUTANTS.values():
            self.assertEqual(reference.count(old), 1)
            self.assertNotEqual(old, new)
            self.assertIn(case, CURATED)


if __name__ == "__main__":
    unittest.main()
