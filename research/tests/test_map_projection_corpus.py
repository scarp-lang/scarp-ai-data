from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import map_projection_corpus as corpus


class MapProjectionTests(unittest.TestCase):
    def test_utf8_order_does_not_normalize_equivalent_spellings(self):
        forms = [('é', 1), ('e\u0301', 2), ('z', 3), ('E', 4)]
        expected = '4\nE 4\ne\u0301 2\nz 3\né 1\n'
        for entries in permutations(forms):
            self.assertEqual(corpus.project(entries, lambda key: key.encode('utf-8')), expected)

    def test_boolean_order_preserves_missing_and_zero_values(self):
        self.assertEqual(corpus.project([(True, 0), (False, 55)], int), '2\nfalse 55\ntrue 0\n')
        self.assertEqual(corpus.project([(False, 0)], int), '1\nfalse 0\n')
        self.assertEqual(corpus.project([], int), '0\n')

    def test_snapshot_oracle_compares_both_versions_and_preserves_input(self):
        original = [(10, 1), (-1, 2), (2, 3)]
        self.assertEqual(corpus.snapshot(original, 2, 9, -1), '3\n-1 2\n2 3\n10 1\n2\n2 9\n10 1\n')
        self.assertEqual(original, [(10, 1), (-1, 2), (2, 3)])
        self.assertEqual(corpus.snapshot([(1, 99)], 2, 10, 2), '1\n1 99\n1\n1 99\n')

    def test_fallback_trace_uses_presence_not_value(self):
        for stored in (0, -7, 5):
            with self.subTest(stored=stored):
                result = corpus.fallback_trace({'': stored}, '', 5)
                self.assertEqual(result, f'fallback 5\neager {stored}\nlazy {stored}\n')
        self.assertEqual(corpus.fallback_trace({'dock': 4}, 'unknown', 5),
                         'fallback 5\neager 5\nfallback 5\nlazy 5\n')

    def test_all_programs_are_exact_and_pending(self):
        rows, digest = corpus.check(corpus.DATA)
        self.assertEqual(len(rows), 4)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(cases), 27)
        self.assertEqual(len({case['id'] for case in cases}), 27)
        self.assertEqual(len({corpus.release.program(row, case)
                              for row in rows for case in row['cases']}), 27)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
            for case in row['cases']:
                self.assertEqual(case['expected']['mode'], 'exec_exact')
                self.assertEqual(case['expected']['stderr'], '')

    def test_canonical_gate_rejects_changed_generated_bytes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.jsonl'
            for bad in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
