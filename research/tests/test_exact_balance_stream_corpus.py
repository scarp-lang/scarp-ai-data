from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import exact_balance_stream_corpus as corpus


class ExactBalanceStreamTest(unittest.TestCase):
    def test_first_minimum_and_all_ties_include_empty_prefix(self):
        self.assertEqual(corpus.reserve((0,2,-2,0)),(0,0,0,4))
        self.assertEqual(corpus.reserve((-2,4,-4)),(2,1,-2,2))

    def test_drawdown_ties_and_zero_loss(self):
        self.assertEqual(corpus.loss_window((5,0,-7,0,7,-7)),(7,1,3))
        self.assertEqual(corpus.loss_window((1,0,2,3)),(0,0,0))

    def test_all_short_sequences_fund_every_prefix_and_keep_earliest_interval(self):
        for events in product(range(-2,3),repeat=4):
            reserve,i,end,ties = corpus.reserve(events)
            prefix = corpus.history(events)
            self.assertEqual(end,sum(events))
            self.assertEqual(ties,sum(v == -reserve for v in prefix))
            self.assertEqual(prefix[i],-reserve)
            self.assertTrue(all(v+reserve>=0 for v in prefix))
            loss,left,right = corpus.loss_window(events)
            if loss:
                self.assertEqual(sum(events[left:right]),-loss)
                best = min(sum(events[i:j]) for i in range(4) for j in range(i+1,5))
                self.assertEqual(loss,-best)

    def test_strict_canonical_shape(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows],[8,9])
        with TemporaryDirectory() as directory:
            path = Path(directory)/'changed.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
