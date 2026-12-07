from fractions import Fraction
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import stream_window_moments_corpus as corpus


class StreamWindowMomentsTest(unittest.TestCase):
    def test_full_windows_exact_on_wide_offset(self):
        n = corpus.N
        self.assertEqual(corpus.spreads((n,n+1,n+1,n+2),2),
                         (Fraction(1,4),0,Fraction(1,4)))

    def test_no_complete_window_and_width_one(self):
        self.assertEqual(corpus.peak((1,2), 3),(-1,0,1))
        self.assertEqual(corpus.peak((1,2), 1),(0,0,1))

    def test_first_peak_and_exact_alarm(self):
        self.assertEqual(corpus.peak((1,3,1,3),2),(0,1,1))
        self.assertEqual(corpus.breach((1,3,1,3),2,(1,1)),(-1,0,3))
        self.assertEqual(corpus.breach((0,0,1,0,0,2),3,(2,9)),(3,1,3))

    def test_width_and_removal_against_independent_pairwise_differences(self):
        for samples in product((-3,0,2),repeat=5):
            for width in (1,2,3,4,5):
                expected = tuple(Fraction(sum((a-b)**2 for a,b in combinations(samples[i:i+width],2)),
                                          width**2) for i in range(len(samples)-width+1))
                self.assertEqual(corpus.spreads(samples,width),expected)

    def test_canonical_and_positive_fixture_widths(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[8,8])
        self.assertTrue(all(case['arguments']['width']>0 for row in rows for case in row['cases']))
        with TemporaryDirectory() as directory:
            path = Path(directory)/'copy.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
