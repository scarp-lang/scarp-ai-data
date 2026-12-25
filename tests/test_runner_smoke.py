import unittest
from unittest.mock import Mock
from scarp_data.core import LOCK
from scarp_data.runner import source_arguments, verify_execution


class RunnerSmokeTests(unittest.TestCase):
    def setUp(self):
        self.attestation = {
            'image': 'sha256:' + 'a' * 64,
            'compiler': {k: LOCK[k] for k in ('version', 'commit')},
            'archive_sha256': LOCK['linux_x64']['sha256'],
        }
        self.version = {'exit_code': 0, 'stdout': 'scarp ' + LOCK['version'], 'stderr': ''}

    def test_pinned_option_order(self):
        self.assertEqual(source_arguments(), ['exec', '--max-steps', '100000', '--', '/input.srp'])

    def test_successful_smoke(self):
        execute = Mock(side_effect=[self.version, {'exit_code': 0, 'stdout': '42\n', 'stderr': ''}])
        self.assertEqual(verify_execution(self.attestation, execute), self.attestation['image'])
        execute.assert_called_with(self.attestation['image'], source_arguments(), '', 'print(42);\n')

    def test_cli_failure_aborts(self):
        execute = Mock(side_effect=[self.version, {'exit_code': 2, 'stdout': '', 'stderr': 'usage'}])
        with self.assertRaisesRegex(ValueError, 'smoke test failed'):
            verify_execution(self.attestation, execute)
        self.assertEqual(execute.call_count, 2)
