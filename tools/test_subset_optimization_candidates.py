import unittest

from check_subset_optimization_candidates import candidates, expected, load, members, unpack

def unpack_answer(name, args):
    tag, *items = expected(name, args).split()
    assert tag == "some"
    return tuple(map(int, items))

class OptimizationTests(unittest.TestCase):
    def test_inventory_unique(self):
        tasks, sources, hashes = load()
        self.assertEqual(len(tasks), 4)
        self.assertEqual(len(hashes), 6)
        for name in sources:
            self.assertEqual(len(candidates(name)), len(set(candidates(name))))

    def test_target_counts_form_complete_partition_of_masks(self):
        for w in range(0, 4096, 19):
            total = 0
            for target in range(-12, 17):
                count, cardinality, witness = unpack_answer("target", (w, target))
                total += count
                if count:
                    weights = unpack(w)
                    items = [i for i in range(4) if (witness >> i) & 1]
                    self.assertEqual(sum(weights[i] - 3 for i in items), target)
                    self.assertEqual(cardinality, len(items))
                else:
                    self.assertEqual((cardinality, witness), (-1, -1))
            self.assertEqual(total, 16)

    def test_partition_imbalance_is_orientation_invariant(self):
        for w in range(0, 4096, 17):
            imbalance, count, witness = unpack_answer("partition", (w,))
            self.assertTrue(witness & 1)
            weights = unpack(w)
            self.assertEqual(imbalance % 2, sum(weights) % 2)
            reversed_word = sum(value << (3 * (3 - i)) for i, value in enumerate(weights))
            self.assertEqual(unpack_answer("partition", (reversed_word,))[:2], (imbalance, count))

    def test_knapsack_values_do_not_decrease_as_capacity_increases(self):
        for weights, values in [(73, 585), (4095, 4095), (200, 0), (17, 9), (0, 4095)]:
            previous = 0
            for cap in range(29):
                value, used, witness = unpack_answer("knapsack", (weights, values, cap))
                self.assertIn((used, value, witness), members(weights, values))
                self.assertLessEqual(used, cap)
                self.assertGreaterEqual(value, previous)
                previous = value

    def test_pareto_matches_literal_dominance_and_retains_equivalent_masks(self):
        for w, v in candidates("pareto"):
            if not 0 <= w < 4096 or not 0 <= v < 4096:
                continue
            scores = members(w, v)
            actual, = unpack_answer("pareto", (w, v))
            for weight, value, witness in scores:
                dominated = any(a <= weight and b >= value and (a, b) != (weight, value)
                                for a, b, _ in scores)
                self.assertEqual(bool(actual & (1 << witness)), not dominated)
        self.assertEqual(unpack_answer("pareto", (0, 0)), (65535,))

    def test_zero_weight_does_not_hide_valuable_items(self):
        self.assertEqual(unpack_answer("knapsack", (0, 4095, 0)), (28, 0, 15))
        self.assertEqual(expected("knapsack", (0, 4095, -1)), "none")
        self.assertEqual(unpack_answer("target", (1755, 0)), (16, 0, 0))
