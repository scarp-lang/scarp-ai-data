"""Independent invariants for matrix chain certificates and harnesses."""
import unittest

from check_matrix_chain_candidates import candidates, expected, harness, load, tree_costs
from scarp_research_release import I64_MIN, I64_MAX

def fields(reply):
    return tuple(map(int, reply.split()[1:]))

def reverse_dims(word):
    return sum(((word >> (2 * i)) & 3) << (2 * (4 - i)) for i in range(5))

class MatrixChainTests(unittest.TestCase):
    def test_plan_order_and_transposition(self):
        for word in range(1024):
            plans = tree_costs(word)
            reflected = tree_costs(reverse_dims(word))
            self.assertEqual(tuple(root for _, root in plans), (3,3,2,1,1))
            self.assertEqual(tuple(price for price, _ in plans),
                             tuple(price for price, _ in reflected)[::-1])

    def test_minimum_rank_and_masks_agree_exhaustively(self):
        for word in range(1024):
            cost, count = fields(expected("optimum", (word,)))
            selected = [fields(expected("select", (word,rank))) for rank in range(count)]
            ordinals = [i for i, _ in selected]
            self.assertEqual(ordinals, sorted(set(ordinals)))
            self.assertEqual(expected("select", (word,count)), "none")
            self.assertEqual(fields(expected("feasible", (word,cost))),
                             (count, sum(1 << i for i in ordinals)))
            self.assertEqual(fields(expected("splits", (word,))),
                             (sum(1 << (root - 1) for root in {root for _,root in selected}),))
            self.assertEqual(expected("feasible", (word,cost - 1)), "some 0 0")

    def test_constant_dimensions_and_extreme_budget(self):
        self.assertEqual(expected("optimum", (0,)), "some 3 5")
        self.assertEqual(expected("optimum", (1023,)), "some 192 5")
        self.assertEqual(expected("feasible", (1023,I64_MIN)), "some 0 0")
        self.assertEqual(expected("feasible", (1023,I64_MAX)), "some 5 31")

    def test_invalid_and_unsafe_harness(self):
        for word in (-1,1024,I64_MIN,I64_MAX):
            self.assertEqual(expected("optimum", (word,)), "none")
            self.assertEqual(expected("select", (word,0)), "none")
        with self.assertRaises(ValueError):
            harness("feasible", (0,"-1); print(0);"), 0)
        with self.assertRaises(ValueError):
            harness("optimum", (True,), 0)

    def test_manifest_inventory_and_deduplicated_examples(self):
        tasks, sources, hashes = load()
        self.assertEqual(len(tasks), 4)
        self.assertEqual(set(tasks), set(sources))
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            rows = candidates(name)
            self.assertEqual(len(rows), len(set(rows)))
            self.assertGreaterEqual(len(rows), 1028)

if __name__ == "__main__":
    unittest.main()
