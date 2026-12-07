from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import budget_boundary_corpus as corpus


def diagnostic(code):
    return json.dumps({'schema_version': 1, 'severity': 'error', 'code': code,
                       'message': 'synthetic fixture', 'span_encoding': 'utf-8-bytes',
                       'column_encoding': 'unicode-scalar', 'position_base': 1}) + '\n'


def passing_report(rows, digest):
    results = []
    for row in rows:
        for case in row['cases']:
            expected = case['expected']
            stderr = diagnostic(expected['token']) if expected['stderr'] == 'json_code' else ''
            observed = {'exit_code': expected['exit_code'], 'stdout': expected['stdout'], 'stderr': stderr}
            results.append({'record': row['id'], 'case': case['id'], 'expected': deepcopy(expected),
                            'pass': True, 'observed': observed})
    header = corpus.report_header(rows, digest, corpus.release.TARGET['linux_x64']['sha256'])
    return {**header, **corpus.summarize(results), 'results': results}


class BudgetBoundaryCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.digest = corpus.checked(corpus.DATA)

    def test_repeat_boundary_has_exact_and_one_short_pairs(self):
        cases = corpus.step_cases()
        for below, exact in zip(cases[0:6:2], cases[1:6:2], strict=True):
            self.assertEqual(below['files'], exact['files'])
            self.assertEqual(int(exact['args'][3]) - int(below['args'][3]), 1)
            self.assertEqual(below['expected']['token'], 'E0017')
            self.assertEqual(exact['expected']['exit_code'], 0)

    def test_capture_cost_counts_utf8_bytes_and_snapshot_per_value(self):
        self.assertEqual(corpus.capture_cost(('',)), 64)
        self.assertEqual(corpus.capture_cost(('é',)), 66)
        self.assertEqual(corpus.capture_cost(('e\u0301',)), 67)
        self.assertEqual(corpus.capture_cost((2, 3)), 144)
        self.assertEqual(corpus.capture_cost(('🛰', 0, '')), 204)

    def test_catalogue_is_pinned_and_only_permits_fixed_cli_fixtures(self):
        all_cases = [case for row in self.rows for case in row['cases']]
        self.assertEqual(len(self.rows), 5)
        self.assertEqual(len(all_cases), 30)
        self.assertEqual(len({case['id'] for case in all_cases}), 30)
        codes = Counter(case['expected']['token'] for case in all_cases if case['expected']['token'])
        self.assertEqual(set(codes), {'E0017', 'E0018', 'E0027', 'E0029', 'E0064'})
        for row in self.rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
        for case in all_cases:
            self.assertEqual(set(case['files']), {'main.srp'})
            self.assertEqual(case['args'][:2], ['exec', '--diagnostic-format=json'])
            self.assertEqual(case['args'][4:], ['--', 'main.srp'])
            self.assertEqual(case['stdin'], '')
            if case['expected']['exit_code']:
                self.assertEqual(case['expected']['stdout'], '')

    def test_checked_rejects_noncanonical_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'test.jsonl'
            for bad in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_CORPUS_BYTES + 1)):
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.checked(path)

    def test_replay_recomputes_diagnostic_codes_and_outcomes(self):
        report = passing_report(self.rows, self.digest)
        replayed = corpus.replay(self.rows, self.digest, report)
        self.assertEqual(replayed['outcomes'], {'pass': 30})
        self.assertFalse(replayed['compiler_execution'])
        self.assertFalse(replayed['license_approval'])
        failure = report['results'][0]
        failure['observed']['stderr'] = diagnostic('E0018')
        with self.assertRaisesRegex(ValueError, 'verdict disagrees'):
            corpus.replay(self.rows, self.digest, report)
        failure['pass'] = False
        with self.assertRaisesRegex(ValueError, 'summary disagrees'):
            corpus.replay(self.rows, self.digest, report)
        report.update(corpus.summarize(report['results']))
        replayed = corpus.replay(self.rows, self.digest, report)
        self.assertEqual(replayed['outcomes'], {'pass': 29, 'fail': 1})
        self.assertFalse(replayed['all_passed'])

    def test_replay_rejects_unpinned_archive_reordered_cases_and_output_changes(self):
        report = passing_report(self.rows, self.digest)
        for change in (
            {'archive_sha256': '0' * 64}, {'cases': 30.0},
            {'results': report['results'][::-1]}, {'results': report['results'][:-1]},
        ):
            with self.subTest(change=tuple(change)), self.assertRaises(ValueError):
                corpus.replay(self.rows, self.digest, {**report, **change})
        report['results'][0]['observed']['stdout'] = 'uncommitted stdout\n'
        with self.assertRaisesRegex(ValueError, 'verdict disagrees'):
            corpus.replay(self.rows, self.digest, report)


if __name__ == '__main__':
    unittest.main()
