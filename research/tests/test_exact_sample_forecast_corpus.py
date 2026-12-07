from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import exact_sample_forecast_corpus as corpus


class ExactSampleForecastTest(unittest.TestCase):
    def test_forward_and_backward_wide_cubic(self):
        scale = 10**80
        samples = [scale*x**3-3*x+1 for x in range(4)]
        for x in (-50,-2,-1,0,1,2,3,4,17,50):
            self.assertEqual(corpus.recurrence(samples,x),scale*x**3-3*x+1)

    def test_independent_oracles_agree_for_each_forecast(self):
        for label, values, x in corpus.FORECAST:
            with self.subTest(label=label):
                coefficients = corpus.polynomial_coefficients(values)
                self.assertEqual(corpus.recurrence(values,x),
                                 sum(c*x**i for i,c in enumerate(coefficients)))

    def test_report_retains_predicted_value_on_mismatch(self):
        self.assertEqual(corpus.audit([0,1,4,9,17]),(2,False,16))
        self.assertEqual(corpus.audit([3,3,3,3,-1]),(0,False,3))

    def test_strict_canonical_and_precise_counts(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[8,8])
        with TemporaryDirectory() as directory:
            path = Path(directory)/'changed.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
