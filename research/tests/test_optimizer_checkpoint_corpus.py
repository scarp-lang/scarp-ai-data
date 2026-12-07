from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import optimizer_checkpoint_corpus as corpus


class OptimizerCheckpointTest(unittest.TestCase):
    def test_initial_state(self):
        self.assertEqual(corpus.history((1,-2),[]), ([1,-2],[0,0],[0,0],0))

    def test_zero_rate_updates_both_moments_without_changing_weights(self):
        self.assertEqual(corpus.history((1,-2),[((2,4),0,0)]),
                         ([1,-2],[1,2],[1,4],1))

    def test_decoupled_decay_uses_weight_not_moment(self):
        weights,m,v,t = corpus.history((8,-4),[((0,0),0.25,0.5)])
        self.assertEqual((weights,m,v,t),([7,Decimal('-3.5')],[0,0],[0,0],1))

    def test_second_step_keeps_first_observation_with_correct_weights(self):
        w,m,v,t = corpus.history((8,-4),[((4,-8),0,0),((0,0),0,0)])
        self.assertEqual((w,m,v,t),([8,-4],[1,-2],[3,12],2))

    def test_canonical_bounds_and_different_forks(self):
        rows,_ = corpus.check(corpus.DATA)
        self.assertEqual([len(r['cases']) for r in rows],[6,6])
        self.assertEqual(len({c['id'] for r in rows for c in r['cases']}),12)
        with TemporaryDirectory() as folder:
            p = Path(folder)/'changed'
            p.write_bytes(corpus.DATA.read_bytes()+b' '*corpus.MAX_BYTES)
            with self.assertRaisesRegex(ValueError,'not canonical'):
                corpus.check(p)


if __name__ == '__main__':
    unittest.main()
