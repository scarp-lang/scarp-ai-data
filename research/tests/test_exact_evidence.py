import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import combinatorics_corpus as corpus
import exact_evidence as evidence
import lexical_compatibility_corpus as lexical
import release_corpus as release


def fixture_report(rows, digest):
    results = []
    for row in rows:
        for case in row['cases']:
            expected = case['expected']
            observed = {key: expected[key] for key in ['exit_code', 'stdout', 'stderr']}
            results.append({'record': row['id'], 'case': case['id'], 'expected': copy.deepcopy(expected),
                            'observed': observed, 'outcome': 'pass'})
    return {**evidence.inventory(rows, digest, executed=True),
            'archive_sha256': release.TARGET['linux_x64']['sha256'],
            'outcomes': {'pass': len(results)}, 'all_passed': True, 'results': results}


class ExactEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.digest = corpus.check(corpus.DATA)
        self.report = fixture_report(self.rows, self.digest)

    def verify(self, report=None):
        return evidence.verify_report(self.rows, self.digest,
                                      self.report if report is None else report)

    def test_historical_success_reports_verify_without_claiming_execution(self):
        result = self.verify()
        self.assertEqual(result['outcomes'], {'pass': 32})
        self.assertTrue(result['all_passed'])
        self.assertFalse(result['compiler_execution'])
        self.assertFalse(result['license_approval'])
        self.assertEqual(result['evidence_authenticity'], 'not independently established')

    def test_failed_and_infrastructure_outcomes_are_preserved_without_promoting(self):
        first, second = self.report['results'][:2]
        first['observed']['stdout'] = 'right value but wrong bytes'
        first['outcome'] = 'fail'
        second['observed'] = {'reason': 'TimeoutExpired'}
        second['outcome'] = 'infrastructure_error'
        self.report['outcomes'] = {'pass': 30, 'fail': 1, 'infrastructure_error': 1}
        self.report['all_passed'] = False
        result = self.verify()
        self.assertFalse(result['all_passed'])
        self.assertEqual(result['outcomes'], self.report['outcomes'])

    def test_tampered_headers_cannot_change_pin_type_or_license(self):
        for mutation in (
            {'corpus_sha256': 'a' * 64}, {'archive_sha256': 'a' * 64},
            {'compiler': {'version': release.PIN['version'], 'commit': '0' * 40}},
            {'license_approval': True}, {'compiler_execution': 1}, {'records': 5.0},
            {'runner': 'Docker'},
        ):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, 'identity'):
                self.verify({**self.report, **mutation})
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            evidence.verify_report(self.rows, '0' * 64, self.report)

    def test_truncation_extra_reordered_and_duplicated_results_are_rejected(self):
        entries = self.report['results']
        for results in (entries[:-1], entries + entries[:1], entries[::-1],
                        entries[1:2] + entries[1:]):
            with self.subTest(size=len(results)), self.assertRaises(ValueError):
                self.verify({**self.report, 'results': results})

    def test_case_identifiers_expectations_observations_and_verdicts_are_bound(self):
        changes = (
            {'case': 'invented'},
            {'record': 'invented'},
            {'expected': {**self.report['results'][0]['expected'], 'exit_code': False}},
            {'observed': {'exit_code': False, 'stdout': '1\n', 'stderr': ''}},
            {'observed': {'reason': 'unknown'}},
            {'observed': {'status': 'infrastructure_error', 'reason': 'ValueError'}},
            {'observed': {'exit_code': 0, 'stdout': '1\n', 'stderr': 'changed'}},
            {'outcome': 'fail'},
            {'extra': 3},
        )
        for mutation in changes:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                entries = self.report['results']
                result = {**entries[0], **mutation}
                self.verify({**self.report, 'results': [result, *entries[1:]]})

    def test_summary_is_recomputed_not_trusted(self):
        for mutation in ({'outcomes': {'pass': 31}}, {'all_passed': 1}, {'all_passed': False}):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, 'summary'):
                self.verify({**self.report, **mutation})

    def test_diagnostic_offsets_are_independently_revalidated(self):
        case = next(
            case for row in lexical.generate() for case in row['cases']
            if case['expected'].get('locations')
        )
        expected = case['expected']
        diagnostic = {
            'schema_version': 1, 'severity': 'error', 'code': expected['diagnostic_code'],
            'message': 'synthetic diagnostic', 'span_encoding': 'utf-8-bytes',
            'column_encoding': 'unicode-scalar', 'position_base': 1,
            'primary': {**expected['locations']['primary'], 'path': 'main.srp'},
            'related': [],
        }

        def observed():
            return {'exit_code': expected['exit_code'], 'stdout': expected['stdout'],
                    'stderr': json.dumps(diagnostic) + '\n'}

        self.assertEqual(evidence.result_status(expected, observed()), 'pass')
        primary = diagnostic['primary']
        primary['span'] = [value + 1 for value in primary['span']]
        self.assertEqual(evidence.result_status(expected, observed()), 'fail')

    def test_report_loader_rejects_duplicate_keys_and_excessive_bytes(self):
        with TemporaryDirectory() as directory:
            report_path = Path(directory) / 'report.json'
            for data in (b'{"a":1,"a":2}', b' ' * (evidence.MAX_REPORT_BYTES + 1)):
                report_path.write_bytes(data)
                with self.assertRaises(ValueError):
                    evidence.replay_report(self.rows, self.digest, report_path)

    def test_cli_replays_success_and_failure_without_rewriting_evidence(self):
        command = [sys.executable, str(Path(corpus.__file__)), 'replay']
        with TemporaryDirectory() as directory:
            report_path = Path(directory) / 'saved.json'
            for failing in (False, True):
                if failing:
                    first = self.report['results'][0]
                    first['observed']['stdout'] = 'intentional mismatch'
                    first['outcome'] = 'fail'
                    self.report['all_passed'] = False
                    self.report['outcomes'] = {'pass': 31, 'fail': 1}
                payload = release.canonical(self.report).encode('utf-8')
                report_path.write_bytes(payload)
                run = subprocess.run([*command, '--report', str(report_path)],
                                     capture_output=True, text=True, timeout=12)
                self.assertEqual(run.returncode, int(failing), run.stderr)
                result = json.loads(run.stdout)
                self.assertEqual(result['report_sha256'], release.sha(payload))
                self.assertEqual(report_path.read_bytes(), payload)

    def test_cli_rejects_missing_evidence_and_any_archive_in_replay(self):
        cmd = [sys.executable, str(Path(corpus.__file__)), 'replay']
        for args in ([], ['--report', 'missing.json', '--archive', 'unused.tar.gz']):
            run = subprocess.run(cmd + args, capture_output=True, text=True, timeout=12)
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertIn('replay requires --report and does not accept --archive', run.stderr)


if __name__ == '__main__':
    unittest.main()
