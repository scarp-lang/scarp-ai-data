from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import axis_probability_corpus as corpus


class AxisProbabilityTest(unittest.TestCase):
    def test_translation_invariance_is_per_group(self):
        g = ((1, 2, -3), (-6, 0, 4))
        base = ((1, 2, 3), (4, 5, 6))
        shifted = ((1001, 1002, 1003), (-996, -995, -994))
        self.assertEqual(corpus.probability_model(base, g, 1),
                         corpus.probability_model(shifted, g, 1))

    def test_uniform_projection_and_distinct_reverse_equations(self):
        x = ((0, 0), (0, 0))
        _, p, dl, dp = corpus.probability_model(x, ((1, -1), (4, 0)), 1)
        self.assertEqual(p, [(Decimal('0.5'), Decimal('0.5'))]*2)
        self.assertEqual(dl, [(1, -1),(2, -2)])
        self.assertEqual(dp, [(0.5,-0.5),(1,-1)])

    def test_normalized_gradient_cannot_respond_to_uniform_shift(self):
        _, _, dl, dp = corpus.probability_model(((1,8,-6),(4,-1,2)), ((1,-4,7),(2,-9,5)), 0)
        with localcontext() as context:
            context.prec = 96
            for columns in (dl, dp):
                self.assertTrue(all(abs(sum(group)) < Decimal('1e-90')
                                    for group in zip(*columns,strict=True)))

    def test_reduction_spreads_only_its_own_channel_weight(self):
        _, reverse = corpus.reduce_model(((10,7,-9),(10,7,-9)), (4,0,-6), 0)
        self.assertEqual(reverse, ((2,0,-3),(2,0,-3)))

    def test_strict_canonical_check(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[6,6,5])
        with TemporaryDirectory() as folder:
            path = Path(folder)/'changed.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
