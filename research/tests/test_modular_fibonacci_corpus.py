from pathlib import Path
import tempfile
import unittest

import modular_fibonacci_corpus as corpus


class ModularFibonacciCorpusTests(unittest.TestCase):
    def test_matrix_oracle_agrees_with_small_direct_integers(self):
        a,b = 0,1
        for n in range(221):
            for m in (1,2,17,25,65521,10**42+7):
                with self.subTest(n=n,m=m):
                    self.assertEqual(corpus.residue(n,m),a%m)
            a,b = b,a+b

    def test_period_agrees_with_independently_enumerated_pairs(self):
        for m in range(1,33):
            with self.subTest(m=m):
                initial = (0,1%m)
                current = initial
                history = set()
                while current not in history:
                    history.add(current)
                    a,b = current
                    current = (b,(a+b)%m)
                self.assertEqual(current,initial)
                self.assertEqual(corpus.period(m),len(history))
                self.assertLessEqual(len(history),m*m)
                self.assertEqual(corpus.residue(corpus.MAX_I64,m),
                                 corpus.residue(corpus.MAX_I64%len(history),m))

    def test_first_zero_is_not_the_complete_period(self):
        self.assertEqual(corpus.residue(8,7),0)
        self.assertNotEqual(corpus.residue(9,7),1)
        self.assertEqual(corpus.period(7),16)
        self.assertEqual(corpus.period(1),1)

    def test_oracle_checks_domain_without_a_recurrence_loop(self):
        for n,m in ((-1,3),(0,0),(24,-1)):
            with self.assertRaises(ValueError):
                corpus.matrix_result(n,m)
        for m in (0,33):
            with self.assertRaises(ValueError):
                corpus.period(m)

    def test_case_inventory_remains_release_pinned_and_pending(self):
        rows,digest=corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertRegex(digest,r'^[0-9a-f]{64}$')
        cases=[case for row in rows for case in row['cases']]
        self.assertEqual(len({case['id'] for case in cases}),24)
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')
            self.assertNotIn('bigint_fibonacci_mod',row['reference'])

    def test_gate_rejects_an_altered_case(self):
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'edited.jsonl'
            path.write_bytes(corpus.DATA.read_bytes().replace(b'zero_index',b'changed'))
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(path)


if __name__=='__main__':
    unittest.main()
