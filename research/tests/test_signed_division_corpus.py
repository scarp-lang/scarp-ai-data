from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import combinatorics_corpus as combinations
import release_corpus as release
import signed_division_corpus as division


class SignedDivisionCorpusTests(unittest.TestCase):
    def test_distinct_pinned_candidate_records_and_cases(self):
        rows, digest = division.check(division.DATA)
        assert rows == division.generate()
        self.assertEqual(digest, release.sha(division.DATA.read_bytes()))
        self.assertEqual(len(rows),5)
        self.assertEqual(sum(len(row['cases']) for row in rows),33)
        self.assertTrue(all(row['compiler'] == release.PIN for row in rows))
        for row in rows:
            self.assertEqual(row['validation'], {'status':'pending'})
            self.assertEqual(row['license_status'], 'pending_review')
            ids = [c['id'] for c in row['cases']]
            self.assertEqual(len(ids),len(set(ids)))
            self.assertTrue(all(release.PIN['commit'] in ref['url']
                                for ref in row['provenance']['source_references']))
        other_ids = {row['id'] for row in release.generate() + combinations.generate()}
        self.assertFalse(other_ids.intersection(row['id'] for row in rows))

    def test_rejects_edited_corpus_even_if_still_valid_json(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'edited.jsonl'
            target.write_bytes(division.DATA.read_bytes().replace(b'fixed-width',b'fixed-size',1))
            with self.assertRaisesRegex(ValueError,'canonical generated content'):
                division.check(target)

    def test_centered_formula_matches_unique_residue_by_enumeration(self):
        for period in range(1,16):
            for phase in range(-41,42):
                allowed = [r for r in range(-period,period)
                           if -period <= 2*r < period and (phase-r) % period == 0]
                self.assertEqual(allowed,[division.centered(phase,period)])

    def test_next_sample_is_the_lower_bound_on_the_offset_grid(self):
        for step in range(1,13):
            for start in range(-30,31):
                for origin in (-17,0,13):
                    visited = [origin + k*step for k in range(-60,61)]
                    self.assertEqual(division.window(start,step,origin),
                                     min(x for x in visited if x>=start))

    def test_exact_ties_even_are_reflected_without_negative_zero(self):
        rows = {row['id']:row for row in division.generate()}
        cases = {case['id']:case for case in rows['scarp-v008-signed-exact-round-even']['cases']}
        for label, value in (
            ('even_positive_tie',2),('odd_positive_tie',4),
            ('even_negative_tie',-2),('odd_negative_tie',-4),
        ):
            arguments = cases[label]['arguments']
            n,d = int(arguments['numerator']),int(arguments['denominator'])
            left,right = n//d,n//d+1
            self.assertEqual(abs(Fraction(n,d)-left),abs(Fraction(n,d)-right))
            self.assertEqual(value % 2,0)
            self.assertEqual(cases[label]['expected']['stdout'], f'{value}\n')

    def test_signed_boundary_cases_distinguish_truncation_from_floor(self):
        rows = {row['id']:row for row in division.generate()}
        locators = {case['id']:case for case in rows['scarp-v008-signed-exact-block-locator']['cases']}
        self.assertEqual(locators['last_previous']['expected']['stdout'], '-1 8\n')
        covers = {case['id']:case for case in rows['scarp-v008-signed-exact-signed-cover']['cases']}
        self.assertEqual(covers['straddle']['expected']['stdout'], '2\n')
        self.assertEqual(covers['empty']['expected']['stdout'], '0\n')
