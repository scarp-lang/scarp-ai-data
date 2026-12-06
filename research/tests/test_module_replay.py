import copy
import json
from pathlib import Path
import tempfile
import unittest

import module_corpus as modules


class ModuleReplayTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.digest = modules.check(modules.DATA)
        self.definitions = [case for row in self.rows for case in row['cases']]
        self.report = {
            **modules.inventory(self.rows, self.digest),
            'compiler_execution': True,
            'compiler': modules.pin(modules.TARGET),
            'archive_sha256': modules.TARGET['linux_x64']['sha256'],
            'runner': modules.RUNNER,
            'outcomes': {'pass': len(self.definitions)},
            'all_passed': True,
            'results': [
                {
                    'record': row['id'],
                    'case': case['id'],
                    'source_graph_sha256': modules.graph_digest(case),
                    'expected': copy.deepcopy(case['expected']),
                    'observed': {key: value for key, value in case['expected'].items()
                                 if key != 'mode'},
                    'status': 'pass',
                }
                for row in self.rows for case in row['cases']
            ],
        }

    def replay(self):
        return modules.replay(self.rows, self.digest, self.report)

    def outcome_index(self, mode):
        return next(index for index, case in enumerate(self.definitions)
                    if case['expected']['mode'] == mode)

    def test_replay_confirms_consistency_not_authenticity(self):
        summary = self.replay()
        self.assertEqual(summary['outcomes'], {'pass': len(self.definitions)})
        self.assertTrue(summary['all_passed'])
        self.assertFalse(summary['compiler_execution'])
        self.assertFalse(summary['license_approval'])
        self.assertEqual(summary['evidence_authenticity'], 'not independently established')

    def test_replay_requires_exact_top_level_provenance(self):
        for field, value in (
            ('archive_sha256', '0' * 64), ('sha256', '0' * 64), ('license_approval', True),
            ('compiler_execution', 1), ('compiler', {'version': 'different'}), ('extra', None),
        ):
            with self.subTest(field=field):
                original = self.report.copy()
                self.report[field] = value
                with self.assertRaisesRegex(ValueError, 'provenance or inventory'):
                    self.replay()
                self.report = original

    def test_replay_never_uses_report_definitions_in_place_of_corpus(self):
        results = self.report['results']
        for field, value in (
            ('source_graph_sha256', '0' * 64), ('record', 'unknown'),
            ('case', 'renamed'), ('expected', {}), ('extra', None),
        ):
            with self.subTest(field=field):
                original = results[0].copy()
                results[0][field] = value
                with self.assertRaisesRegex(ValueError, 'definition does not match'):
                    self.replay()
                results[0] = original

    def test_missing_extra_duplicated_and_reordered_cases_fail(self):
        results = self.report['results']
        for invalid in (results[:-1], [*results, results[0]],
                        [results[0], *results[:-1]], list(reversed(results))):
            with self.subTest(length=len(invalid)), self.assertRaises(ValueError):
                self.report['results'] = invalid
                self.replay()

    def test_normalized_diagnostic_checks_code_owner_status_and_output(self):
        index = self.outcome_index('verify_diagnostic')
        result = self.report['results'][index]
        for key, val in (
            ('primary_source', 'wrong/' + result['observed']['primary_source']),
            ('diagnostic_code', 'E9998'), ('exit_code', 0), ('stdout', 'stray output'),
        ):
            with self.subTest(key=key):
                original = result['observed'].copy()
                result['observed'][key] = val
                with self.assertRaisesRegex(ValueError, 'verdict does not match'):
                    self.replay()
                result['observed'] = original

    def test_failed_runs_replay_only_with_truthful_counts(self):
        execution = self.report['results'][self.outcome_index('exec_exact')]
        execution['observed']['stderr'] = 'unexpected\n'
        execution['status'] = 'fail'
        diagnostic = self.report['results'][self.outcome_index('verify_diagnostic')]
        diagnostic['observed'] = {'status': 'infrastructure_error', 'reason': 'compiler timeout'}
        diagnostic['status'] = 'infrastructure_error'
        with self.assertRaisesRegex(ValueError, 'summary does not match'):
            self.replay()
        counts = {'pass': len(self.definitions) - 2, 'fail': 1, 'infrastructure_error': 1}
        self.report.update(outcomes=counts, all_passed=False)
        output = self.replay()
        self.assertFalse(output['all_passed'])
        self.assertEqual(output['outcomes'], counts)

    def test_report_reader_rejects_duplicate_keys_and_returns_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.json'
            path.write_text(json.dumps(self.report), encoding='utf-8')
            report, digest = modules.read_json(path, modules.MAX_REPORT_BYTES)
            self.assertEqual(report, self.report)
            self.assertEqual(digest, modules.digest_bytes(path.read_bytes()))
            path.write_text('{"all_passed": true, "all_passed": false}', encoding='utf-8')
            with self.assertRaises(ValueError):
                modules.read_json(path, modules.MAX_REPORT_BYTES)
