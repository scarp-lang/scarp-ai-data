import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from scarp_data.core import read_jsonl, write_jsonl
from scarp_data.generate import generate
from scarp_data.snapshot import read_candidate, read_object


class CanonicalCorpusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'records.jsonl'
        self.rows = generate()
        write_jsonl(self.path, self.rows)

    def test_canonical_file(self):
        self.assertEqual(read_candidate(self.path)[0], self.rows)

    def test_crlf_rejected(self):
        self.path.write_bytes(self.path.read_bytes().replace(b'\n', b'\r\n'))
        with self.assertRaisesRegex(ValueError, 'canonical JSONL'):
            read_candidate(self.path)

    def test_unsorted_rejected(self):
        write_jsonl(self.path, list(reversed(self.rows)))
        with self.assertRaisesRegex(ValueError, 'canonical JSONL'):
            read_candidate(self.path)

    def test_nonfinite_json_rejected(self):
        for token in ('NaN', 'Infinity', '-Infinity'):
            self.path.write_text('{"value":' + token + '}\n', encoding='utf-8')
            for reader in (read_jsonl, read_object):
                with self.subTest(token=token, reader=reader.__name__):
                    with self.assertRaisesRegex(ValueError, 'non-JSON numeric constant'):
                        reader(self.path)

    def test_cli_check_rejects_noncanonical_file(self):
        self.path.write_bytes(self.path.read_bytes() + b'\n')
        result = subprocess.run([sys.executable, '-m', 'scarp_data', 'check', '--input', str(self.path)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('canonical JSONL', result.stderr)
