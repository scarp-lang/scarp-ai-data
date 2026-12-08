"""Independent checks of exact numeric qualification cases and argument binding."""
import itertools
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_properties import MAX, MIN, cases, domains
from individual_quality import render_harness
from individual_record import read_record


class CircularSumTests(unittest.TestCase):
    slug = "maximum-circular-sum"

    def oracle(self, readings):
        return expected_output(self.slug, {"xs": list(map(str, readings))})

    def test_exact_bounds_and_empty_behavior(self):
        for readings, expected in (
            ([], "none\n"),
            ([MIN], f"some {MIN}\n"),
            ([MIN] * 64, f"some {MIN}\n"),
            ([MAX] * 64, f"some {64 * MAX}\n"),
            ([MAX, MIN, MAX], f"some {2 * MAX}\n"),
            ([-2, 0, -7], "some 0\n"),
        ):
            with self.subTest(readings=readings):
                self.assertEqual(self.oracle(readings), expected)

    def test_exhaustive_small_domains_have_rotational_and_reflection_invariance(self):
        for args in domains(self.slug):
            values = list(map(int, args["xs"]))
            expected = self.oracle(values)
            n = len(values)
            self.assertEqual(self.oracle(values[::-1]), expected)
            for i in range(n if n <= 5 else 3):
                self.assertEqual(self.oracle(values[i:] + values[:i]), expected)

    def test_circular_walk_witness_independent_of_linear_slice_enumeration(self):
        for values in itertools.product((MIN, -1, 0, MAX), repeat=3):
            # Walk ring edges explicitly to verify a realized score and bound
            # instead of relying on the doubled-list representation.
            actual_score = int(self.oracle(values).split()[1])
            scores = []
            for start in range(len(values)):
                cursor, current = start, 0
                for _ in values:
                    current += values[cursor]
                    scores.append(current)
                    cursor = (cursor + 1) % len(values)
            self.assertIn(actual_score, scores)
            self.assertTrue(all(score <= actual_score for score in scores))

    def test_harness_types_canonicality_and_immutable_source(self):
        for xs in (None, [True], [str(MIN-1)], [str(MAX+1)], [1], ["+1"], ["0"] * 65, ["-0"]):
            with self.subTest(xs=xs), self.assertRaises(ValueError):
                render_harness(self.slug, {"xs": xs})
        empty = render_harness(self.slug, {"xs": []})
        self.assertIn("option<bigint>", empty)
        self.assertIn("assert(original == [list: <integer>]);", empty)
        source = render_harness(self.slug, {"xs": [str(MAX), str(MIN)]})
        self.assertIn(f"bind original = [list: {MAX}, {MIN}];", source)
        self.assertIn("max_circular_sum(original)", source)
        self.assertIn(f"assert(original == [list: {MAX}, {MIN}]);", source)

    def test_long_extreme_cases_reach_real_property_suite(self):
        path = DATA_DIR / (self.slug + ".json")
        planned = cases(self.slug, read_record(path), expected_output)
        by_arguments = {tuple(c["arguments"]["xs"]): c["stdout"] for c in planned}
        self.assertEqual(by_arguments[(str(MAX),) * 64], f"some {MAX * 64}\n")
        self.assertEqual(by_arguments[(str(MIN),) * 64], f"some {MIN}\n")
        self.assertEqual(by_arguments[(str(MAX), str(MIN)) * 32], f"some {MAX}\n")


class BinomialTests(unittest.TestCase):
    slug = "exact-binomial"

    def oracle(self, n, k):
        return expected_output(self.slug, {"n": str(n), "k": str(k)})

    def test_pascal_lattice_independent_of_multiplicative_recurrence(self):
        row = [1]
        for n in range(201):
            for k in {0, min(n, 1), n // 2, min(n, n // 2 + 1), max(0, n - 1), n}:
                self.assertEqual(self.oracle(n, k), f"ok {row[k]}\n")
                self.assertEqual(self.oracle(n, k), self.oracle(n, n - k))
            self.assertEqual(sum(row), 2**n)
            row = [a + b for a, b in zip([0, *row], [*row, 0], strict=True)]

    def test_exact_midpoint_and_invalid_bounds(self):
        self.assertEqual(self.oracle(67, 33), "ok 14226520737620288370\n")
        for n, k in ((0, 1), (200, 201), (201, 0), (MIN, MIN), (MAX, 1),
                     (0, MIN), (200, MAX), (-1, 0), (2, -1)):
            with self.subTest(n=n, k=k):
                self.assertEqual(self.oracle(n, k), "error out_of_range\n")

    def test_only_signed_canonical_decimal_strings_get_into_source(self):
        for args in ({"n": True, "k": "0"}, {"n": "0", "k": "-0"},
                     {"n": "0", "k": str(MAX + 1)}, {"n": "0", "k": "0; print(0)"},
                     {"k": "0"}, {"n": "0", "k": "0", "expected": "false"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                render_harness(self.slug, args)
        source = render_harness(self.slug, {"n": str(MIN), "k": str(MAX)})
        self.assertIn(f"binomial_exact({MIN}, {MAX})", source)
        self.assertIn('case Err(e) { print("error", e); }', source)
        self.assertIn('case Ok(v) { print("ok", v); }', source)
