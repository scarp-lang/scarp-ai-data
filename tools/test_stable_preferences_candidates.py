"""Test layout, rank dominance, and orientation independent of native replay."""
from itertools import product
import unittest

import check_stable_preferences_candidates as stable
from scarp_research_release import I64_MAX, I64_MIN


class StablePreferenceTests(unittest.TestCase):
    def test_every_preference_array_uses_one_distinct_base_six_code(self):
        profiles = {stable.rankings(code) for code in range(216)}
        self.assertEqual(profiles, set(product(stable.PERMUTATIONS, repeat=3)))

    def test_matching_encoding_and_inverse_are_consistent(self):
        self.assertEqual(tuple(map(stable.encode, stable.PERMUTATIONS)), (5, 7, 11, 15, 19, 21))
        for assignment in stable.PERMUTATIONS:
            reverse = stable.invert(assignment)
            self.assertEqual(stable.invert(reverse), assignment)
            self.assertTrue(all(reverse[assignment[person]] == person for person in range(3)))

    def test_every_sampled_optimum_is_componentwise_not_merely_lexicographic(self):
        by_code = {stable.encode(assignment): assignment for assignment in stable.PERMUTATIONS}
        for a, b in stable.pairs():
            left, right = stable.rankings(a), stable.rankings(b)
            matchings = stable.stable_matchings(a, b)
            self.assertGreaterEqual(len(matchings), 1)
            expected_left = by_code[stable.oracle("left", (a, b))]
            expected_right = by_code[stable.oracle("right", (a, b))]
            self.assertIn(expected_left, matchings)
            self.assertIn(expected_right, matchings)
            for actual in matchings:
                self.assertTrue(all(x <= y for x, y in zip(
                    stable.score(expected_left, left), stable.score(actual, left))))
                self.assertTrue(all(x <= y for x, y in zip(
                    stable.score(stable.invert(expected_right), right),
                    stable.score(stable.invert(actual), right))))

    def test_swapping_sides_transposes_matching_and_blocking_mask(self):
        by_code = {stable.encode(assignment): assignment for assignment in stable.PERMUTATIONS}
        for a, b in stable.pairs()[::7]:
            proposed = by_code[stable.oracle("left", (a, b))]
            self.assertEqual(stable.oracle("right", (b, a)), stable.encode(stable.invert(proposed)))
            self.assertEqual(stable.oracle("count", (a, b)), stable.oracle("count", (b, a)))
            for assignment in stable.PERMUTATIONS:
                mask = stable.oracle("audit", (a, b, stable.encode(assignment)))
                reversed_mask = stable.oracle("audit", (b, a, stable.encode(stable.invert(assignment))))
                swapped = sum(((mask >> (3*i+j)) & 1) << (3*j+i)
                              for i, j in product(range(3), repeat=2))
                self.assertEqual(reversed_mask, swapped)

    def test_fixed_witnesses_expose_orientation_and_multiplicity(self):
        self.assertEqual(stable.oracle("left", (1, 76)), 21)
        self.assertEqual(stable.oracle("right", (1, 76)), 15)
        self.assertEqual(stable.oracle("count", (5, 97)), 3)
        self.assertEqual(stable.oracle("audit", (0, 0, 15)), 9)

    def test_rejects_duplicate_partners_and_signed_extremes(self):
        valid = set(map(stable.encode, stable.PERMUTATIONS))
        for code in range(27):
            result = stable.oracle("audit", (81, 22, code))
            self.assertEqual(result is not None, code in valid)
        for bad in (I64_MIN, -1, 216, I64_MAX):
            self.assertIsNone(stable.oracle("left", (bad, 0)))
            self.assertIsNone(stable.oracle("right", (0, bad)))
        for bad in (True, 2**63, "0; print(9)", [1], 1.0):
            self.assertFalse(stable.accepts("audit", (0, 0, bad)))

    def test_manifests_and_qualification_rows_are_unique(self):
        tasks, sources, hashes = stable.records()
        self.assertEqual(set(tasks), set(stable.ARITY))
        self.assertEqual(set(sources), set(tasks))
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            probes = stable.candidates(name)
            self.assertEqual(len(probes), len(set(probes)))
            self.assertTrue(all(stable.accepts(name, row) for row in probes))
            self.assertTrue(any(stable.oracle(name, row) is None for row in probes))


if __name__ == "__main__":
    unittest.main()
