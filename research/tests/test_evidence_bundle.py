"""Offline evidence replay tests, using synthetic reports rather than Docker."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import evidence_bundle as bundle
import test_contrastive
import test_release_corpus


class BundleTests(unittest.TestCase):
    HEAD = 'c' * 40

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        # Reuse canonical mocked executor fixtures. These reports are purely
        # test data, never represented as trusted GitHub evidence.
        release = test_release_corpus.ExecutionTests()
        release.setUp()
        self.release = release.report()[1]
        contrastive = test_contrastive.ContrastiveTests()
        contrastive.setUp()
        self.contrastive = contrastive.report()
        self.write(bundle.RELEASE, self.release)
        self.write(bundle.CONTRASTIVE, self.contrastive)

    def write(self, name, value):
        (self.directory / name).write_text(json.dumps(value)+'\n', encoding='utf-8')

    def assemble(self):
        return bundle.assemble(self.directory, self.HEAD, bundle.release_corpus.DATA, bundle.contrastive.DATA)

    def command(self, mode, expected=None):
        arguments = ['evidence_bundle.py', mode, str(self.directory), '--expected-head', expected or self.HEAD]
        with patch('sys.argv', arguments), redirect_stdout(io.StringIO()):
            with patch.object(bundle, 'checked_head', return_value=expected or self.HEAD) as head:
                result = bundle.main()
        self.assertEqual(head.call_count, 2)
        return result

    def test_real_verifiers_replay_the_two_report_formats(self):
        self.assertEqual(self.command('seal'), 0)
        self.assertEqual(self.command('verify'), 0)
        sealed = json.loads((self.directory / bundle.MANIFEST).read_text(encoding='utf-8'))
        self.assertEqual(sealed['repository_commit'], self.HEAD)
        self.assertIs(sealed['license_approval'], False)
        self.assertEqual(sealed['evidence_authenticity'], 'not independently established')
        self.assertTrue(sealed['all_passed'])
        self.assertEqual(sealed['reports'][bundle.RELEASE]['compiler_tag'], 'v0.0.8-alpha.1')
        self.assertEqual(sealed['reports'][bundle.CONTRASTIVE]['compiler_tag'], 'v0.0.7-alpha.5')
        for filename, evidence in sealed['reports'].items():
            self.assertEqual(evidence['sha256'], hashlib.sha256((self.directory / filename).read_bytes()).hexdigest())

    def test_refuses_to_overwrite_manifest(self):
        self.assertEqual(self.command('seal'), 0)
        with self.assertRaises(FileExistsError):
            self.command('seal')

    def test_manifest_cannot_be_replayed_against_other_commit(self):
        self.assertEqual(self.command('seal'), 0)
        with self.assertRaisesRegex(ValueError, 'contradicts'):
            self.command('verify', 'd' * 40)

    def test_no_manifest_for_missing_report(self):
        (self.directory / bundle.CONTRASTIVE).unlink()
        with self.assertRaises(FileNotFoundError):
            self.command('seal')
        self.assertFalse((self.directory / bundle.MANIFEST).exists())

    def test_valid_but_reencoded_reports_invalidate_existing_bundle(self):
        self.assertEqual(self.command('seal'), 0)
        path = self.directory / bundle.RELEASE
        path.write_bytes(path.read_bytes() + b'\n')
        self.assertTrue(self.assemble()['all_passed'])
        with self.assertRaisesRegex(ValueError, 'contradicts'):
            self.command('verify')

    def test_case_identity_mismatch_prevents_manifest_creation(self):
        self.release['results'][0]['cases'][0]['source_sha256'] = '0' * 64
        self.write(bundle.RELEASE, self.release)
        with self.assertRaisesRegex(ValueError, 'report case identity'):
            self.command('seal')
        self.assertFalse((self.directory / bundle.MANIFEST).exists())

    def test_consistent_failure_still_seals_and_returns_nonzero(self):
        first = self.release['results'][0]
        first['cases'][0]['actual'] = {'exit_code':1, 'stdout':'', 'stderr':'wrong diagnostic'}
        first['cases'][0]['status'] = first['status'] = 'fail'
        for key in ('records','cases'):
            self.release[key]['pass'] -= 1
            self.release[key]['fail'] = 1
        self.release['all_passed'] = False
        self.write(bundle.RELEASE, self.release)
        self.assertEqual(self.command('seal'), 1)
        self.assertEqual(self.command('verify'), 1)
        self.assertFalse(self.assemble()['all_passed'])

    def test_rejects_nonfinite_duplicate_or_nonobject_json(self):
        for raw in (b'[]', b'{"x":NaN}', b'{"x":1,"x":2}'):
            with self.subTest(raw=raw):
                p = self.directory / bundle.RELEASE
                p.write_bytes(raw)
                with self.assertRaises(ValueError):
                    bundle.read_json(p, 4096)

    def test_rejects_oversized_evidence_before_decoding(self):
        with self.assertRaisesRegex(ValueError, 'outside bounds'):
            bundle.read_json(self.directory / bundle.RELEASE, 8)

    def test_rejects_linked_evidence(self):
        alias = self.directory / 'linked.json'
        try:
            alias.symlink_to(self.directory / bundle.RELEASE)
        except OSError as exc:
            self.skipTest(f'symlink unavailable: {exc}')
        with self.assertRaisesRegex(ValueError, 'not a regular evidence file'):
            bundle.read_json(alias, 4096)

    def test_requires_exact_full_reviewed_commit(self):
        with patch.object(bundle.subprocess, 'check_output') as git:
            with self.assertRaisesRegex(ValueError, 'full reviewed commit'):
                bundle.checked_head(self.directory, 'main')
            git.assert_not_called()
        with patch.object(bundle.subprocess, 'check_output', return_value='f'*40+'\n'):
            with self.assertRaisesRegex(ValueError, 'not the reviewed commit'):
                bundle.checked_head(self.directory, self.HEAD)

    def test_rejects_tracked_changes_even_on_reviewed_commit(self):
        with patch.object(bundle.subprocess, 'check_output', side_effect=[self.HEAD+'\n', ' M config/compiler.json\n']):
            with self.assertRaisesRegex(ValueError, 'clean tracked'):
                bundle.checked_head(self.directory, self.HEAD)
