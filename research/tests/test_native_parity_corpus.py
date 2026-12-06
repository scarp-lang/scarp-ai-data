from copy import deepcopy
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import native_parity_corpus as native
import release_corpus as release


def outcome(status, stdout='', stderr=''):
    return {'exit_code':status,'stdout':stdout,'stderr':stderr}


class NativeParityCorpusTests(unittest.TestCase):
    def test_inventory_and_case_ids_are_deterministic(self):
        rows,digest=native.check(native.DATA)
        self.assertEqual(rows,native.generate())
        self.assertEqual(digest,release.sha(native.DATA.read_bytes()))
        self.assertEqual(len(rows),6)
        self.assertEqual(sum(len(row['cases']) for row in rows),44)
        for row in rows:
            self.assertEqual(row['compiler'],release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')
            ids=[case['id'] for case in row['cases']]
            self.assertEqual(len(ids),len(set(ids)))

    def test_exit_mapping_has_deliberate_nonprinting_boundaries(self):
        self.assertEqual([native.process_status(v) for v in (-1,0,1,124,125,126,127,256)],
                         [126,0,1,124,125,126,126,126])
        self.assertEqual(native.lazy(0,2)['integer_result'],3)
        self.assertEqual(native.lazy(-3,-7)['integer_result'],10)
        self.assertEqual(native.loop(18,25)['integer_result'],81)

    def test_canonical_gate_rejects_substituted_source(self):
        with TemporaryDirectory() as folder:
            source=Path(folder)/'altered.jsonl'
            source.write_bytes(native.DATA.read_bytes().replace(b'return 7',b'return 8',1))
            with self.assertRaisesRegex(ValueError,'canonical'):
                native.check(source)

    def test_native_images_must_be_regular_elf64_x86_64_files(self):
        with TemporaryDirectory() as folder:
            image=Path(folder)/'image'
            self.assertFalse(native.valid_executable(image))
            header=bytearray(64)
            header[:6]=b'\x7fELF\x02\x01'
            header[16:20]=b'\x02\x00\x3e\x00'
            image.write_bytes(header)
            self.assertTrue(native.valid_executable(image))
            link=Path(folder)/'link'
            link.symlink_to(image)
            self.assertFalse(native.valid_executable(link))
            header[18]=0x03
            image.write_bytes(header)
            self.assertFalse(native.valid_executable(image))

    def test_differential_runner_separates_emit_stdout_and_exit_status(self):
        case=native.branch(123)
        self.assertEqual(case['integer_result'],126)
        for observed,wanted in (
            ([outcome(0,'126\n'),outcome(0),outcome(126)],'pass'),
            ([outcome(0,'125\n'),outcome(0),outcome(126)],'fail'),
            ([outcome(0,'126\n'),outcome(0),outcome(0,'126\n')],'fail'),
            ([outcome(0,'126\n'),outcome(0,'unexpected'),outcome(126)],'fail'),
        ):
            with TemporaryDirectory() as folder, patch.object(native,'capture',side_effect=observed) as run, \
                    patch.object(native,'valid_executable',return_value=True):
                path=Path(folder)
                actual,_=native.evaluate_case(Path('/fixed-compiler'),case,path)
                self.assertEqual(actual,wanted)
                self.assertEqual((path/'standalone.srp').read_text(),case['source'])
                self.assertEqual((path/'wrapped.srp').read_text(),case['source']+'print(main());\n')
                if observed[1]['stdout']:
                    self.assertEqual(run.call_count,2)

    def test_validation_categorizes_timeouts_separately(self):
        row=native.generate()[0]
        fixture={**row,'cases':[row['cases'][0]]}
        with patch.object(native,'evaluate_case',side_effect=subprocess.TimeoutExpired('fixed',1)):
            report=native.evaluate(Path('/fixed-compiler'),[fixture])
        self.assertEqual(report[0]['outcome'],'infrastructure_error')
        self.assertEqual(report[0]['observed'], {'reason':'TimeoutExpired'})


class NativeParityReplayTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.digest = native.check(native.DATA)
        results = []
        for row in self.rows:
            for case in row['cases']:
                results.append({
                    **native.evidence_case(row['id'], case), 'outcome': 'pass',
                    'observed': {
                        'interpreter': outcome(0, case['interpreter_stdout']),
                        'emission': outcome(0),
                        'native': outcome(case['native_exit_status']),
                    },
                })
        self.report = {
            **native.inventory(self.rows, self.digest, executed=True),
            'archive_sha256': native.TARGET['linux_x64']['sha256'],
            'all_passed': True, 'outcomes': {'pass': len(results)}, 'results': results,
        }

    def replay(self, report):
        return native.replay(self.rows, self.digest, report)

    def test_replay_checks_every_case_without_claiming_a_new_execution(self):
        checked = self.replay(self.report)
        self.assertEqual(checked['outcomes'], {'pass': 44})
        self.assertTrue(checked['all_passed'])
        self.assertIs(checked['compiler_execution'], False)
        self.assertIs(checked['license_approval'], False)
        self.assertEqual(checked['evidence_authenticity'], 'not independently established')

    def test_provenance_counts_and_boolean_types_are_pinned(self):
        for key, bad_value in (
            ('archive_sha256', 'a' * 64), ('corpus_sha256', 'b' * 64),
            ('compiler', {'version': '0.0.8-alpha.1', 'commit': 'f' * 40}),
            ('compiler_execution', 1), ('license_approval', 0), ('records', 7),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'provenance'):
                self.replay({**self.report, key: bad_value})

    def test_an_omission_reordering_or_altered_expectation_is_rejected(self):
        report = deepcopy(self.report)
        results = report['results']
        with self.assertRaisesRegex(ValueError, 'missing or extra'):
            self.replay({**report, 'results': results[:-1]})
        with self.assertRaisesRegex(ValueError, 'definition'):
            self.replay({**report, 'results': [results[1], results[0], *results[2:]]})
        results[0]['expected']['exit_status'] = 0
        with self.assertRaisesRegex(ValueError, 'definition'):
            self.replay(report)

    def test_each_phase_is_rechecked_instead_of_trusting_a_pass_label(self):
        for phase, altered in (
            ('interpreter', outcome(0, 'wrong\n')),
            ('emission', outcome(1, stderr='rejected')),
            ('native', outcome(0, 'unexpected output')),
            ('native', outcome(-9)),
            ('native', None),
        ):
            with self.subTest(phase=phase, altered=altered):
                report = deepcopy(self.report)
                observed = report['results'][0]['observed']
                observed[phase] = altered
                if phase == 'emission':
                    observed['native'] = None
                with self.assertRaisesRegex(ValueError, 'verdict'):
                    self.replay(report)

    def test_native_execution_cannot_follow_failed_emission(self):
        self.report['results'][0]['observed']['emission'] = outcome(1)
        with self.assertRaisesRegex(ValueError, 'requires quiet successful emission'):
            self.replay(self.report)

    def test_failures_and_infrastructure_errors_are_consistent_evidence(self):
        bad, infrastructure = self.report['results'][:2]
        bad['observed']['native'] = outcome(-9)
        bad['outcome'] = 'fail'
        infrastructure['observed'] = {'reason': 'TimeoutExpired'}
        infrastructure['outcome'] = 'infrastructure_error'
        with self.assertRaisesRegex(ValueError, 'summary'):
            self.replay(self.report)
        counts = {'pass': 42, 'fail': 1, 'infrastructure_error': 1}
        fixed = {**self.report, 'all_passed': False, 'outcomes': counts}
        self.assertEqual(self.replay(fixed)['outcomes'], counts)
        self.assertFalse(self.replay(fixed)['all_passed'])
        infrastructure['observed']['reason'] = 'a made-up message'
        with self.assertRaisesRegex(ValueError, 'infrastructure reason'):
            self.replay(fixed)

    def test_malformed_process_records_are_rejected(self):
        report = self.report
        observed = report['results'][0]['observed']
        for bad in (
            outcome(True), outcome(256), outcome(-128), outcome(0, None),
            outcome(0, 'x' * (512 * 1024)), {**outcome(0), 'extra': None},
        ):
            observed['interpreter'] = bad
            with self.assertRaises(ValueError):
                self.replay(report)

    def test_cli_replay_does_not_touch_compiler_or_accept_symlinks(self):
        with TemporaryDirectory() as folder, patch.object(
            native.module_corpus, 'prepare_compiler', side_effect=AssertionError('offline only'),
        ), patch.object(native, 'evaluate', side_effect=AssertionError('offline only')):
            path = Path(folder) / 'evidence.json'
            path.write_text(release.canonical(self.report) + '\n', encoding='utf-8')
            output = io.StringIO()
            args = ['native', 'replay', '--report', str(path)]
            with patch('sys.argv', args), redirect_stdout(output):
                self.assertEqual(native.main(), 0)
            self.assertIn(release.sha(path.read_bytes()), output.getvalue())
            link = Path(folder) / 'linked.json'
            link.symlink_to(path)
            with patch('sys.argv', ['native', 'replay', '--report', str(link)]):
                with self.assertRaisesRegex(ValueError, 'not a regular evidence file'):
                    native.main()
            path.write_bytes(b' ' * (native.MAX_REPORT_BYTES + 1))
            with patch('sys.argv', args), self.assertRaisesRegex(ValueError, 'size outside bounds'):
                native.main()
