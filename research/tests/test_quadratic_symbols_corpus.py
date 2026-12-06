from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import lifetime_control_corpus
import quadratic_symbols_corpus as symbols
import release_corpus as release


class QuadraticSymbolCorpusTests(unittest.TestCase):
    def test_inventory_is_canonical_and_does_not_claim_unpublished_builtins(self):
        rows, digest = symbols.check(symbols.DATA)
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(len(row['cases']) for row in rows), 20)
        self.assertEqual(digest, release.sha(symbols.DATA.read_bytes()))
        other = {row['id'] for row in release.generate() + lifetime_control_corpus.generate()}
        self.assertFalse(other.intersection(row['id'] for row in rows))
        for row in rows:
            self.assertEqual(row['compiler'], release.PIN)
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertNotIn('bigint_jacobi', row['reference'])
            ids = [case['id'] for case in row['cases']]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(all(release.PIN['commit'] in ref['url']
                                for ref in row['provenance']['source_references']))

    def test_euler_oracle_matches_exhaustive_squares_at_small_primes(self):
        for p in (3, 5, 7, 11, 17, 29, 43, 101):
            squares = {x*x % p for x in range(1,p)}
            for a in range(-2*p, 2*p):
                r = a % p
                self.assertEqual(symbols.prime_symbol(a,p), 0 if r == 0 else 1 if r in squares else -1)

    def test_positive_composite_symbol_is_not_a_square_certificate(self):
        pair = next(row for row in symbols.generate() if row['id'].endswith('pair-symbol'))
        cases = {case['id']: case['expected']['stdout'] for case in pair['cases']}
        self.assertEqual(cases['nonwitness'], '1\n')
        self.assertNotIn(2, {x*x % 15 for x in range(15)})
        self.assertEqual(cases['common_to_one'], '0\n')
        self.assertEqual(cases['repeated'], '1\n')
        self.assertEqual(cases['repeated_zero'], '0\n')

    def test_canonical_guard_rejects_a_changed_prime_precondition(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'altered.jsonl'
            content = symbols.DATA.read_bytes()
            altered = content.replace(b'positive odd prime p', b'positive odd integer p', 1)
            self.assertNotEqual(content, altered)
            path.write_bytes(altered)
            with self.assertRaisesRegex(ValueError, 'canonical generated content'):
                symbols.check(path)
