"""Independent finite invariants for alignment evidence and its input boundary."""
from itertools import product
from math import comb
import unittest

import check_edit_alignment_candidates as edit
from scarp_research_release import I64_MAX, I64_MIN


def script_digits(code):
    digits = []
    while code:
        code, digit = divmod(code, 4)
        digits.append(digit)
    return tuple(reversed(digits))


class AlignmentOracles(unittest.TestCase):
    def test_script_inventory_agrees_with_delannoy_identity(self):
        for left, right in product(range(4), repeat=2):
            expected = sum(comb(left, k) * comb(right, k) * 2**k
                           for k in range(min(left, right) + 1))
            inventory = edit.script_inventory(left, right)
            self.assertEqual(len(set(inventory)), expected)
            self.assertEqual(inventory, tuple(sorted(inventory)))

    def test_word_codes_are_complete_and_ordered_by_length(self):
        by_length = [tuple(word for word in edit.WORDS if len(word) == size) for size in range(4)]
        self.assertEqual(by_length, [tuple(product(range(3), repeat=n)) for n in range(4)])
        self.assertEqual(len(set(edit.WORDS)), 40)

    def test_symmetric_unit_profile_and_exact_match(self):
        for a, b in product(range(40), repeat=2):
            forward, optimal, restriction = edit.solve(a, b, 0)
            reverse, other, backward_restriction = edit.solve(b, a, 0)
            self.assertEqual((forward, len(optimal), restriction),
                             (reverse, len(other), backward_restriction))
            if a == b:
                self.assertEqual((forward, len(optimal), restriction), (0, 1, 0))

    def test_empty_boundary_respects_asymmetric_gap_prices(self):
        for word, (deletion, insertion, substitution) in product(range(40), edit.WEIGHTS):
            profile = edit.WEIGHTS.index((deletion, insertion, substitution))
            length = len(edit.WORDS[word])
            outward = edit.solve(word, 0, profile)
            inward = edit.solve(0, word, profile)
            self.assertEqual(outward, (deletion * length, (2 * (4**length - 1) // 3,), 0))
            self.assertEqual(inward, (insertion * length, (4**length - 1,), 0))

    def test_rank_is_sequence_order_not_numeric_value_order(self):
        self.assertEqual(edit.solve(1, 2, 1), (3, (1, 11, 14), 0))
        for a, b, profile in product(range(13), range(13), range(4)):
            _, scripts, _ = edit.solve(a, b, profile)
            as_words = tuple(map(script_digits, scripts))
            self.assertEqual(as_words, tuple(sorted(set(as_words))))
            self.assertIsNone(edit.oracle("unrank", (a, b, profile, len(scripts))))

    def test_restriction_is_nonnegative_and_only_penalizes_mismatches(self):
        for a, b, profile in product(range(13), range(13), range(4)):
            score, _, extra = edit.solve(a, b, profile)
            deletion, insertion, _ = edit.WEIGHTS[profile]
            self.assertGreaterEqual(extra, 0)
            self.assertLessEqual(score + extra,
                                 deletion * len(edit.WORDS[a]) + insertion * len(edit.WORDS[b]))

    def test_all_integer_boundaries_and_harness_injection(self):
        for bad in (I64_MIN, -1, 40, I64_MAX):
            self.assertIsNone(edit.oracle("distance", (bad, 0, 0)))
        for bad in (-1, 4, I64_MAX):
            self.assertIsNone(edit.oracle("count", (0, 0, bad)))
        for bad in (True, 2**63, "1); print(9);", [1], 1.0):
            self.assertFalse(edit.accepts("unrank", (0, 0, 0, bad)))
        self.assertIn("edit_distance(-9223372036854775808, 1, 2)",
                      edit.harness("distance", (I64_MIN, 1, 2), 0))

    def test_manifest_and_property_rows_are_distinct_and_replayable(self):
        tasks, sources, hashes = edit.records()
        self.assertEqual(set(tasks), set(edit.ARITY))
        self.assertEqual(set(sources), set(tasks))
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            rows = edit.candidates(name)
            self.assertEqual(len(rows), len(set(rows)))
            self.assertTrue(all(edit.accepts(name, row) for row in rows))
            self.assertTrue(any(edit.oracle(name, row) is None for row in rows))


if __name__ == "__main__":
    unittest.main()
