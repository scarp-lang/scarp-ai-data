"""Check exact weighted-distribution oracle invariants and harness safety."""
from itertools import product
import unittest

from check_dice_distribution_candidates import candidates, expected, harness, load, outcomes
from scarp_research_release import I64_MAX, I64_MIN

def fields(result):
    return tuple(map(int, result.split()[1:]))

class WeightedDistributionTests(unittest.TestCase):
    def test_every_die_pair_is_partitioned_by_compare(self):
        for a, b in product(range(1,64), repeat=2):
            result = fields(expected("compare", (a,b)))
            self.assertEqual(sum(result), len(outcomes(a))*len(outcomes(b)))
            self.assertEqual(result, fields(expected("compare", (b,a)))[::-1])

    def test_threshold_prefixes_extend_by_exact_conditional_cardinality(self):
        for a, b in product(range(1,64,3), repeat=2):
            previous = 0
            for target in range(5):
                count, total = fields(expected("threshold", (a,b,target)))
                interval = count - previous
                for rank in range(interval):
                    pair = fields(expected("unrank", (a,b,target,rank)))
                    self.assertEqual(sum(pair), target)
                self.assertEqual(expected("unrank", (a,b,target,interval)), "none")
                previous = count
            self.assertEqual(previous, total)

    def test_dominance_respects_normalized_equivalent_distributions(self):
        self.assertEqual(expected("dominance", (21,42)), "some 1 1")
        self.assertEqual(expected("dominance", (17,4)), "some 0 0")
        self.assertEqual(expected("dominance", (16,1)), "some 1 0")

    def test_invalid_inputs_and_extreme_controls(self):
        self.assertEqual(expected("threshold", (63,63,I64_MAX)), "some 81 81")
        self.assertEqual(expected("threshold", (63,63,I64_MIN)), "some 0 81")
        self.assertEqual(expected("unrank", (63,63,2,I64_MAX)), "none")
        self.assertEqual(expected("compare", (0,63)), "none")
        with self.assertRaises(ValueError):
            harness("threshold", (1,1,"0); print(1);"), 0)
        with self.assertRaises(ValueError):
            harness("compare", (1,True), 0)

    def test_manifests_and_families_have_finite_unique_inventories(self):
        tasks, sources, hashes = load()
        self.assertEqual(len(tasks), 4)
        self.assertEqual(set(tasks), set(sources))
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            rows = candidates(name)
            self.assertEqual(len(rows), len(set(rows)))
            self.assertGreater(len(rows), 4000)

if __name__ == "__main__":
    unittest.main()
