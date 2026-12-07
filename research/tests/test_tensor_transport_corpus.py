from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import tensor_transport_corpus as corpus


class TensorTransportTest(unittest.TestCase):
    def test_padded_cells_have_no_adjoint(self):
        x = ((1,2,4),(8,16,32))
        seed = ((0,0,1,2,3,0),(0,0,4,5,6,0))
        y,grad = corpus.evaluate(x,seed,corpus.padded_cyclic(),-7)
        self.assertEqual(y, [[2,4,-7,-7,-7,1], [16,32,-7,-7,-7,8]])
        self.assertEqual(grad, [[0,0,0],[0,0,0]])

    def test_transposed_prefix_routes_the_reverse_suffix(self):
        y,grad = corpus.evaluate(((1,2,4),(8,16,32)),((1,-1),(2,-2),(4,-4)),
                                 corpus.transposed_prefix(),0)
        self.assertEqual(y,[[1,8],[3,24],[7,56]])
        self.assertEqual(grad,[[7,6,4],[-7,-6,-4]])

    def test_repeated_coordinates_add_and_cancel(self):
        y,grad = corpus.evaluate(((1,2,4),(8,16,32)),((1,-1,2,4,3,-3),(0,2,3,0,0,1)),
                                 corpus.repeated_reverse(),0)
        self.assertEqual(y,[[4,4,2,2,1,1],[32,32,16,16,8,8]])
        self.assertEqual(grad,[[0,6,0],[1,3,2]])

    def test_all_tasks_are_distinct_and_canonical(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[5,5,5])
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}),15)
        with TemporaryDirectory() as folder:
            p = Path(folder)/'changed.jsonl'
            p.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(p)


if __name__ == '__main__':
    unittest.main()
