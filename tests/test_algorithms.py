import unittest
from collections import Counter
from math import factorial, gcd, isqrt
from scarp_data.algorithms import algorithms
from scarp_data.generate import generate
from scarp_data.audit import audit
from scarp_data.core import check_all


class AlgorithmTests(unittest.TestCase):
    def setUp(self):
        self.rows = algorithms()

    def outputs(self, family):
        return [r['expected']['stdout'].strip() for r in self.rows if r['family']==family]

    def test_factorial_oracle(self):
        self.assertEqual(self.outputs('factorial_loop'), [str(factorial(n)) for n in (0,1,5,8,11)])

    def test_euclid_oracle(self):
        self.assertEqual(self.outputs('euclid'), [str(gcd(a,b)) for a,b in ((0,17),(21,14),(81,27),(35,64),(144,96))])

    def test_sqrt_oracle(self):
        self.assertEqual(self.outputs('integer_sqrt'), [str(isqrt(n)) for n in (0,1,15,16,82)])

    def test_prime_boundaries(self):
        self.assertEqual(self.outputs('prime_trial'), ['false','false','false','false','true'])

    def test_fibonacci_boundaries(self):
        self.assertEqual(self.outputs('fibonacci_loop'), ['0','1','8','34','233'])

    def test_sign_boundaries(self):
        self.assertEqual(self.outputs('sign_classification'), ['-1','-1','0','1','1'])

    def test_bigint_exact(self):
        self.assertEqual(self.outputs('bigint_add')[1], str(10**30))
        self.assertEqual(self.outputs('bigint_multiply')[2], str(10**52))

    def test_candidate_only(self):
        self.assertTrue(all(r['validation']=={'status':'pending'} for r in self.rows))
        check_all(self.rows)

    def test_audit(self):
        rows=generate(); info=audit(rows)
        self.assertEqual(info['records'],len(rows))
        self.assertEqual(info['families'],len({r['family'] for r in rows}))
        self.assertEqual(info['splits'],dict(Counter(r['split'] for r in rows)))
        self.assertEqual(info['compiler_verified'],0)
        self.assertLess(info['lexical_templates'],len(rows))

    def test_empty_audit(self):
        with self.assertRaises(ValueError): audit([])
