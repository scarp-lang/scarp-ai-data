from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import combinatorics_corpus
import lifetime_control_corpus as lifetime
import release_corpus as release
import signed_division_corpus


class LifetimeControlCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.digest = lifetime.check(lifetime.DATA)
        cls.by_slug = {row['id'].removeprefix('scarp-v008-lifetime-'): row for row in cls.rows}

    def test_distinct_cases_are_pinned_candidates_not_release_approvals(self):
        self.assertEqual(len(self.by_slug), 5)
        self.assertEqual(self.digest, release.sha(lifetime.DATA.read_bytes()))
        self.assertEqual(sum(len(row['cases']) for row in self.rows), 30)
        others = release.generate() + combinatorics_corpus.generate() + signed_division_corpus.generate()
        self.assertFalse({row['id'] for row in others}.intersection(row['id'] for row in self.rows))
        for row in self.rows:
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['compiler'], release.PIN)
            self.assertEqual(len({case['id'] for case in row['cases']}), 6)
            refs = row['provenance']['source_references']
            self.assertEqual(len(refs), 3)
            self.assertTrue(all(release.PIN['commit'] in item['url'] for item in refs))

    def test_snapshot_outputs_are_checked_independently(self):
        cases = {case['id']: case for case in self.by_slug['first-snapshot']['cases']}
        self.assertEqual(cases['clear']['expected']['stdout'], 'full\n\n')
        self.assertEqual(cases['unicode']['expected']['stdout'], '日本\nभारत\n')
        self.assertIn('print(got[0]);\nprint(got[1]);', cases['yes']['harness'])

    def test_dispatch_and_loop_have_separate_unused_and_early_exit_cases(self):
        routes = self.by_slug['route-command']['cases']
        cases = {row['id']: row['expected']['stdout'] for row in routes}
        self.assertEqual((cases['negative'], cases['unused']), ('k:undo\n', 'unrouted\n'))
        self.assertEqual(lifetime.audit_loop('x', 6, 20), 'x*x*x*')
        self.assertEqual(lifetime.audit_loop('x', 0, 20), '')
        self.assertEqual(lifetime.audit_loop('x', 20, 0), '')

    def test_gate_rejects_even_a_small_edit_to_an_authored_record(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'edited.jsonl'
            path.write_bytes(lifetime.DATA.read_bytes().replace(b'owned label', b'other label', 1))
            with self.assertRaisesRegex(ValueError, 'canonical'):
                lifetime.check(path)

    def test_case_generation_preserves_escaped_and_unicode_text(self):
        receipt = {c['id']: c for c in self.by_slug['receipt-label']['cases']}
        self.assertEqual(receipt['escaped']['expected']['stdout'], 'line\nend\n')
        self.assertEqual(receipt['unicode']['expected']['stdout'], 'क🌍\n')
        self.assertIn(r'line\n', receipt['escaped']['harness'])
        self.assertEqual(receipt['backslash']['expected']['stdout'], 'a\\b\n')
