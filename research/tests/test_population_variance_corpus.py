import itertools
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

import population_variance_corpus as corpus


class PopulationVarianceCorpusTests(unittest.TestCase):
    def test_exact_identity_matches_direct_moments_for_signed_examples(self):
        for values in itertools.product(range(-3,4),repeat=3):
            with self.subTest(values=values):
                samples = tuple(map(Fraction,values))
                mean = sum(samples)/3
                variance,gradient = corpus.exact_population(values,Fraction(-3,2))
                self.assertEqual(variance,sum((x-mean)**2 for x in samples)/3)
                self.assertEqual(gradient,tuple(mean-x for x in samples))
                self.assertEqual(sum(gradient),0)

    def test_translation_and_gradient_sign_invariance(self):
        source = (Fraction(1,17),Fraction(3,11),Fraction(-7,13))
        shift = 1 << 120
        before, positive = corpus.exact_population(source,11)
        after, negative = corpus.exact_population((x+shift for x in source),-11)
        self.assertEqual(before,after)
        self.assertEqual(positive,tuple(-x for x in negative))

    def test_constant_and_empty_populations_are_distinct(self):
        variance, gradient = corpus.exact_population([7],-4)
        self.assertIsInstance(variance,Fraction)
        self.assertEqual((variance,gradient),(0,(0,)))
        with self.assertRaises(ValueError):
            corpus.exact_population([])

    def test_portable_shift_uses_exact_binary_lattice(self):
        rows,_ = corpus.check(corpus.DATA)
        row = rows[-1]
        for case in row['cases']:
            args = case['args']
            x,y = args['samples']
            anchor = args['offset']
            for value in (x,y):
                self.assertEqual(Fraction(value-anchor),Fraction(value)-Fraction(anchor))
            self.assertIn('-offset',case['source'])
            self.assertEqual(case['expected']['stdout'],'true\n'*3)

    def test_case_ids_are_unique_and_records_remain_candidates(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        names = [case['id'] for row in rows for case in row['cases']]
        self.assertEqual(len(set(names)),20)
        for row in rows:
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['compiler'],corpus.release.PIN)

    def test_generation_gate_rejects_appended_data(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'candidate.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'{}\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(path)


if __name__=='__main__':
    unittest.main()
