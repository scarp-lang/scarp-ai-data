from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import normalization_scale_corpus as corpus


class NormalizationScaleTest(unittest.TestCase):
    def test_direction_at_binary64_limit(self):
        unit,rms,_,_ = corpus.stats((corpus.M,corpus.M,corpus.M),(0,0,0),0)
        self.assertEqual(float(rms),corpus.M)
        self.assertTrue(all(0.57 < float(v) < 0.58 for v in unit))

    def test_radial_and_tangential_derivatives(self):
        unit,rms,du,dr = corpus.stats((3,4),(3,4),2)
        self.assertEqual(unit,(Decimal('0.6'),Decimal('0.8')))
        self.assertEqual(du,(0,0))
        self.assertAlmostEqual(float(dr[1]/dr[0]),4/3)
        self.assertAlmostEqual(float(rms),5/(2**0.5))

    def test_tangential_gradient_is_orthogonal(self):
        unit,_,du,_ = corpus.stats((-6,2,1),(1,2,-5),1)
        with localcontext() as ctx:
            ctx.prec = 110
            dot = sum(x*y for x,y in zip(unit,du,strict=True))
        self.assertLess(abs(dot), Decimal('1e-100'))

    def test_relative_subnormal_bound_excludes_zero(self):
        test = corpus.bound('v',Decimal.from_float(corpus.T),relative=True)
        self.assertNotIn(',0.0,',test)
        self.assertTrue(test.startswith('within(v,'))

    def test_zero_group_has_no_direction(self):
        with self.assertRaisesRegex(ValueError,'nonzero axis'):
            corpus.stats((0,0),(0,0),0)

    def test_canonical_file_and_record_sizes(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[5,6,6,6])
        with TemporaryDirectory() as directory:
            path = Path(directory)/'copy.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
