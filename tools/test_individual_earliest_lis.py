"""Verify witness optimality separately from brute-force oracle enumeration."""
from bisect import bisect_left
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_properties import MIN, MAX, cases, domains
from individual_quality import render_harness
from individual_record import read_record


SLUG = "earliest-longest-increasing-subsequence"


def parse(values):
    out = expected_output(SLUG, {"xs": list(map(str, values))})
    declared, *witness = map(int, out.splitlines())
    if declared != len(witness):
        raise ValueError("inconsistent witness length")
    return witness


def optimal_length(values):
    # Patience sorting checks exact length without reproducing the Scarp
    # suffix recurrence or the oracle's descending subset combinations.
    tails = []
    for x in values:
        i = bisect_left(tails, x)
        if i == len(tails):
            tails.append(x)
        else:
            tails[i] = x
    return len(tails)


class EarliestLisTests(unittest.TestCase):
    def test_signed_limits_and_empty_witness(self):
        self.assertEqual(parse([]), [])
        self.assertEqual(parse([MIN]), [0])
        self.assertEqual(parse([MAX, MIN, 0, MAX]), [1, 2, 3])
        self.assertEqual(parse([MIN, MIN, 0, 0, MAX, MAX]), [0, 2, 4])

    def test_indices_break_ties_independently_of_value_order(self):
        self.assertEqual(parse([3, 1, 4, 2, 5]), [0, 2, 4])
        self.assertEqual(parse([0, 3, 2, 4]), [0, 1, 3])
        self.assertEqual(parse([3, 4, 1, 2]), [0, 1])
        self.assertEqual(parse([9, 1, 3, 5]), [1, 2, 3])

    def test_exhaustive_small_and_signed_domains_are_optimal_canonical_witnesses(self):
        for args in domains(SLUG):
            values = list(map(int, args["xs"]))
            witness = parse(values)
            self.assertEqual(len(witness), optimal_length(values))
            self.assertEqual(witness, sorted(set(witness)))
            readings = [values[i] for i in witness]
            self.assertTrue(all(a < b for a, b in zip(readings, readings[1:])))

            # Replacing any index by an earlier feasible one cannot leave
            # enough remaining slots in a canonical earliest witness.
            previous = -1
            for offset, chosen in enumerate(witness):
                remaining = len(witness) - offset - 1
                for prior in range(previous + 1, chosen):
                    if previous >= 0 and values[prior] <= values[previous]:
                        continue
                    continuations = (v for v in values[prior+1:] if v > values[prior])
                    self.assertLess(optimal_length(continuations), remaining)
                previous = chosen

    def test_harness_preserves_extremes_and_witness_indices(self):
        src = render_harness(SLUG, {"xs": [str(MAX), str(MIN), str(MAX)]})
        self.assertIn(f"bind original = [list: {MAX}, {MIN}, {MAX}];", src)
        self.assertIn(f"assert(original == [list: {MAX}, {MIN}, {MAX}]);", src)
        self.assertIn("print(list_len(witness));", src)
        self.assertIn("print(witness[i]);", src)

    def test_harness_rejects_invalid_encoding_and_oversize_lists(self):
        for xs in (None, "0", [0], ["0"] * 17, ["-0"], ["00"], [str(MAX + 1)],
                   [str(MIN - 1)], [False]):
            with self.subTest(xs=xs), self.assertRaises(ValueError):
                render_harness(SLUG, {"xs": xs})
        with self.assertRaises(ValueError):
            render_harness(SLUG, {"xs": [], "result": "empty"})

    def test_generated_wide_descending_and_ascending_cases_remain(self):
        path = DATA_DIR / (SLUG + ".json")
        generated = cases(SLUG, read_record(path), expected_output)
        by_argument = {tuple(c["arguments"]["xs"]): c["stdout"] for c in generated}
        self.assertEqual(by_argument[tuple(map(str, range(16, 0, -1)))], "1\n0\n")
        self.assertEqual(by_argument[tuple(map(str, range(16)))],
                         "16\n" + "".join(f"{i}\n" for i in range(16)))
