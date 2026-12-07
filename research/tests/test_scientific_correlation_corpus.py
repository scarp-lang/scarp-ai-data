from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import islice, product
import unittest

import scientific_correlation_corpus as corpus


class ScientificCorrelationTests(unittest.TestCase):
    def test_angular_and_centered_answers_separate_on_shifted_anticorrelation(self):
        centered,angular=corpus.coefficients((1,2,3),(13,12,11))
        self.assertEqual(centered,-1)
        self.assertGreater(angular,0.8)
        self.assertEqual(corpus.coefficients((-1,0,1),(1,-2,1)),(0.0,0.0))

    def test_centered_invariance_under_exact_integer_shift_and_scale(self):
        for a,b in islice(product(product(range(-2,3),repeat=3),repeat=2),1300):
            if len(set(a))==1 or len(set(b))==1:
                continue
            centered,_=corpus.coefficients(a,b)
            change,_=corpus.coefficients(tuple(-3*x+15 for x in a),tuple(2*x-14 for x in b))
            self.assertEqual(change,-centered)

    def test_opposite_extreme_values_keep_finite_orientation(self):
        maximum=float.fromhex('0x1.fffffffffffffp+1023')
        self.assertEqual(corpus.coefficients((maximum,0,-maximum),(-1,0,1)),(-1.0,-1.0))
        self.assertEqual(corpus.coefficients((3e-300,4e-300),(6e300,8e300)),(1.0,1.0))

    def test_domain_oracle_does_not_treat_constant_pearson_as_zero(self):
        for a,b in (((1,1),(1,-1)),((0,1),(0,0)),((1,2),(1,)),((7,),(7,))):
            with self.subTest(a=a,b=b),self.assertRaises(ValueError):
                corpus.coefficients(a,b)

    def test_fixture_windows_and_thresholds_contrast_directions(self):
        case=corpus.window_cases()[0]
        self.assertEqual(case['arguments']['left_start'],1)
        self.assertEqual(case['arguments']['right_start'],2)
        self.assertIn('close(scores[0], 1.0',case['harness'])
        directions={case['id']:case['expected']['stdout'] for case in corpus.classification_cases()}
        self.assertEqual(directions['trend_direction_negative_despite_positive_dot'],'opposed\n')
        self.assertEqual(directions['trend_direction_uncorrelated'],'unaligned\n')

    def test_canonical_and_pending_fixtures(self):
        rows,digest=corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}),23)
        self.assertEqual(len({corpus.release.program(row,case) for row in rows for case in row['cases']}),23)
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
        with TemporaryDirectory() as directory:
            file=Path(directory)/'wrong.jsonl'
            file.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(file)


if __name__ == '__main__':
    unittest.main()
