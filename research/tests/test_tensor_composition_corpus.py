from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import tensor_composition_corpus as corpus


class TensorCompositionTests(unittest.TestCase):
    def test_rectangular_reference_multiplication_preserves_rows_and_columns(self):
        left = ((1, 2, 3), (4, 5, 6))
        right = ((7, 8), (9, 10), (11, 12))
        self.assertEqual(corpus.product(left,right), ((58,64),(139,154)))
        self.assertEqual(corpus.product(((2,-3,5),),((1,),(1,),(1,))), ((4,),))

    def test_transpose_bias_vjp_matches_directional_derivative_exactly(self):
        features = ((2,-1,7),(5,3,-4))
        bias = (9,-2,1)
        upstream = ((2,3),(4,-1),(1,-2))
        output, d_features, d_bias = corpus.broadcast_vjp(features,bias,upstream)
        features_change = ((1,0,-1),(2,-4,3))
        bias_change = (2,-3,5)
        changed = tuple(tuple(x+d for x,d in zip(line,delta,strict=True))
                        for line,delta in zip(features,features_change,strict=True))
        changed_bias = tuple(x+d for x,d in zip(bias,bias_change,strict=True))
        changed_output = tuple(tuple(row[j] + changed_bias[j] for row in changed) for j in range(3))
        actual = sum((a-b)*u for a,b,u in zip(corpus.flatten(changed_output),
                                             corpus.flatten(output),corpus.flatten(upstream),strict=True))
        predicted = sum(a*b for a,b in zip(corpus.flatten(d_features),corpus.flatten(features_change),strict=True))
        predicted += sum(a*b for a,b in zip(d_bias,bias_change,strict=True))
        self.assertEqual(actual,predicted)
        self.assertEqual(d_bias,(5,3,-1))

    def test_empty_axes_and_partition_shape_survive_printing(self):
        matmul = corpus.batched_cases()[-1]
        self.assertEqual(matmul['expected']['stdout'],
                         'tensor<float, 2, 2, 2> [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]\n')
        concat = corpus.concat_cases()[-1]
        self.assertEqual(concat['expected']['stdout'],
                         'tensor<float, 2, 1> [8.0, -7.0]\ntensor<float, 2, 0> []\n'
                         'tensor<float, 2, 1> [3.0, 6.0]\n')

    def test_axis_mixes_are_not_equivalent_on_rectangular_inputs(self):
        row_example = corpus.reduction_cases()[0]['expected']['stdout']
        column_example = corpus.reduction_cases()[2]['expected']['stdout']
        self.assertEqual(row_example, 'tensor<float, 2> [-6.0, 15.0]\n'
                                      'tensor<float, 2, 3> [4.0, 4.0, 4.0, -2.0, -2.0, -2.0]\n')
        self.assertEqual(column_example, 'tensor<float, 3> [5.0, 9.0, -2.0]\n'
                                         'tensor<float, 2, 3> [0.0, 4.0, -2.0, 0.0, 4.0, -2.0]\n')

    def test_stable_and_pinned_pending_inventory(self):
        rows, digest = corpus.check(corpus.DATA)
        fixtures = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for case in fixtures}),21)
        self.assertEqual(len({case['source'] for case in fixtures}),21)
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})

    def test_canonical_gate_rejects_golden_changes(self):
        with TemporaryDirectory() as directory:
            p = Path(directory) / 'fixture.jsonl'
            for bad in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                p.write_bytes(bad)
                with self.assertRaisesRegex(ValueError,'canonical'):
                    corpus.check(p)


if __name__ == '__main__':
    unittest.main()
