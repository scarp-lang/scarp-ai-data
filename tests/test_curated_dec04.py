import unittest
from scarp_data import curated
from scarp_data.curated_dec04 import generate


class Dec04Tasks(unittest.TestCase):
    def setUp(self):
        self.rows = {r['id'].removeprefix('scarp-task-'): r for r in generate()}

    def test_distinct_pending_cases(self):
        self.assertEqual(len(self.rows), 5)
        self.assertEqual(sum(len(r['cases']) for r in self.rows.values()), 40)
        for r in self.rows.values():
            self.assertEqual(r['validation'], {'status':'pending'})
            self.assertEqual(r['license_status'], 'pending_review')
            self.assertEqual(len({c['id'] for c in r['cases']}), 8)
            self.assertEqual(len({curated.canonical(c['arguments']) for c in r['cases']}), 8)
            self.assertTrue(all(curated.PIN['commit'] in u for u in r['provenance']['syntax_references']))

    def check_outputs(self, name, expected):
        actual = {c['id']: c['expected']['stdout'] for c in self.rows[name]['cases']}
        self.assertEqual(actual, {k:v+'\n' for k,v in expected.items()})

    def test_first_index(self):
        self.check_outputs('first-index', dict(empty='none',single_hit='some 0',single_miss='none',duplicates='some 0',last='some 2',negative='some 1',extreme='some 1',full='some 63'))

    def test_longest_rise(self):
        self.check_outputs('longest-rise',dict(empty='0',single='1',plateau='3',decreasing='1',restart='4',extremes='3',all_equal='1',full='64'))

    def test_unicode_scalar_offsets(self):
        self.check_outputs('unicode-location',dict(empty_both='0',empty_needle='0',missing='-1',multibyte='2',repeated='1',case='-1',normalization='-1',escaped='1'))

    def test_bigint_invariants(self):
        for c in self.rows['bigint-divmod']['cases']:
            n,d=(int(c['arguments'][k]['value']) for k in ('n','d'))
            q,r=map(int,c['expected']['stdout'].split())
            self.assertEqual(n,q*d+r)
            self.assertTrue(0<=r<d)
        self.assertEqual(self.rows['bigint-divmod']['cases'][1]['expected']['stdout'], '1'+'0'*40+' 0\n')

    def test_decimal_rounding(self):
        self.check_outputs('decimal-ratio',dict(zero='0.00',third='0.33',two_thirds='0.67',even_tie='0.12',odd_tie='0.38',negative_tie='-0.38',negative_zero='0.00',large='1000000.00'))

    def test_reproducible_generation(self):
        self.assertEqual(generate(),generate())
