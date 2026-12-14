"""Control tests for the balanced binary span dataset qualification."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_balanced_binary_span as balanced


class BalancedSpanTests(unittest.TestCase):
    def test_linear_oracle_against_direct_span_enumeration(self):
        for n in range(9):
            for xs in itertools.product((0, 1), repeat=n):
                matches = (
                    (l, r) for l in range(n) for r in range(l + 1, n + 1)
                    if xs[l:r].count(0) == xs[l:r].count(1)
                )
                best = min(matches, key=lambda p: (p[0] - p[1], p[0]), default=None)
                expected = "none\n" if best is None else f"some {best[0]} {best[1]}\n"
                self.assertEqual(balanced.oracle(xs), expected, xs)

    def test_invalid_bit_never_returns_a_partial_answer(self):
        self.assertEqual(balanced.oracle((0, 1, 2, 1, 0)), "none\n")

    def test_curated_examples_validate(self):
        _, explicit, unique = balanced.validate()
        self.assertEqual(len(explicit), 16)
        self.assertEqual(set(explicit.values()), unique)

    def test_noncanonical_and_out_of_range_arguments_are_rejected(self):
        for bad in ("-0", "00", "9223372036854775808", True):
            with self.subTest(bad=bad):
                self.reject_edit(lambda data: data["cases"][0]["arguments"].update(xs=[bad]), "empty")

    def test_valid_harness_for_different_arguments_is_rejected(self):
        self.reject_edit(
            lambda data: data["cases"][0].update(harness=balanced.harness((1, 0))),
            "harness",
        )

    def test_wrong_expected_earliest_tie_is_rejected(self):
        def change(data):
            target = next(row for row in data["cases"] if row["id"] == "earliest_tie")
            target["expected"]["stdout"] = "some 1 3\n"

        self.reject_edit(change, "oracle")

    def reject_edit(self, edit, diagnostic):
        record = json.loads(balanced.DATA.read_text(encoding="utf-8"))
        edit(record)
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "candidate.json"
            candidate.write_text(json.dumps(record), encoding="utf-8")
            with patch.object(balanced, "DATA", candidate):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    balanced.validate()


if __name__ == "__main__":
    unittest.main()
