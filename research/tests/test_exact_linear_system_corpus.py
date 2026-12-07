from fractions import Fraction
from math import gcd
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import exact_linear_system_corpus as corpus


class ExactLinearSystemTest(unittest.TestCase):
    def test_zero_rank_can_be_inconsistent(self):
        self.assertEqual(corpus.eliminate((0,0,0,0,0,0)),('family',None))
        self.assertEqual(corpus.eliminate((0,0,0,0,1,0)),('inconsistent',None))

    def test_eliminate_swaps_in_a_nonzero_pivot(self):
        self.assertEqual(corpus.eliminate((0,2,3,1,5,-2)),
                         ('unique',(Fraction(-3,2),Fraction(5,2))))

    def test_wide_near_singular_kernel_never_narrows(self):
        n = corpus.N
        self.assertEqual(corpus.eliminate((n,n-1,n+1,n,2*n-1,2*n+1)),
                         ('unique',(1,1)))

    def test_all_unique_triplets_have_minimal_denominators_and_exact_residuals(self):
        for label, values in (*corpus.RANK,*corpus.RATIONAL,*corpus.INTEGER):
            a,b,c,d,u,v = values
            status,x,y,m = corpus.rational_result(values)
            with self.subTest(label=label):
                self.assertGreater(m,0)
                self.assertEqual(gcd(gcd(x,y),m),1)
                if status == 'unique':
                    self.assertEqual((a*x+b*y,c*x+d*y),(u*m,v*m))
                else:
                    self.assertEqual((x,y,m),(0,0,1))

    def test_lattice_requires_integer_coordinates_without_truncation(self):
        self.assertEqual(corpus.integer_result((1,0,0,2,5,1)),('fractional',0,0))
        self.assertEqual(corpus.integer_result((1,0,0,2,5,-4)),('integer',5,-2))

    def test_strict_check_and_record_counts(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[7,8,7])
        with TemporaryDirectory() as directory:
            path = Path(directory)/'changed.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
