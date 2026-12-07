from math import log
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import logit_numerics_corpus as corpus


class LogitNumericsTests(unittest.TestCase):
    def test_extreme_equal_scores_do_not_destroy_target_uncertainty(self):
        for score in (1e308,-1e308):
            partition,loss,logprob,logs=corpus.distribution((score,score),0)
            self.assertEqual(partition,score)
            self.assertEqual(loss,log(2))
            self.assertEqual(logprob,-log(2))
            self.assertEqual(logs,(-log(2),-log(2)))

    def test_representable_common_offset_does_not_change_normalized_values(self):
        things=(3,-9,2,3)
        _,loss,prob,logs=corpus.distribution(things,2)
        for offset in (2**40,-(2**40)):
            _,shifted_loss,shifted_prob,shifted_logs=corpus.distribution(
                tuple(x+offset for x in things),2)
            self.assertEqual((shifted_loss,shifted_prob,shifted_logs),(loss,prob,logs))

    def test_softmax_vjp_uniform_oracle_matches_closed_form_and_tiny_tails(self):
        self.assertEqual(corpus.softmax_gradient((7,7,7,7),(1,2,3,4)),
                         (-0.375,-0.125,0.125,0.375))
        leading,left,right=corpus.softmax_gradient((0,-40,-75),(1,-1,2))
        self.assertGreater(leading,0)
        self.assertLess(left,0)
        self.assertGreater(right,0)
        self.assertAlmostEqual(leading+left+right,0.0,places=30)

    def test_softplus_keeps_representable_tail_and_signed_upstream(self):
        values,reverse=corpus.softplus_pair((-80,80,-800,0),(-2,1,1,-3))
        self.assertGreater(values[0],1e-36)
        self.assertLess(reverse[0],-1e-36)
        self.assertEqual(values[1],80.0)
        self.assertEqual(reverse[1],1.0)
        self.assertEqual((values[2],reverse[2]),(0.0,0.0))
        self.assertEqual((values[3],reverse[3]),(log(2),-1.5))

    def test_inequality_checks_keep_exact_zero_and_local_floors_distinct(self):
        self.assertEqual(corpus.assert_near('value',0.0,2e-16),'value == 0.0')
        self.assertIn('2e-16',corpus.assert_near('value',5e-42,2e-16))
        self.assertNotIn('2e-16',corpus.assert_near('value',5e-42))
        self.assertTrue(corpus.degenerate_leading((0,-40,-75),0))
        self.assertFalse(corpus.degenerate_leading((0,-40,-75),1))

    def test_inventory_pending_and_canonical_bytes(self):
        rows,digest=corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}),24)
        self.assertEqual(len({corpus.release.program(row,case) for row in rows for case in row['cases']}),24)
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
        with TemporaryDirectory() as directory:
            p=Path(directory)/'mutated.jsonl'
            p.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(p)


if __name__ == '__main__':
    unittest.main()
