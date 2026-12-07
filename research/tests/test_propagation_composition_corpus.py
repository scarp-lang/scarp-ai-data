from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import propagation_composition_corpus as corpus


class PropagationCompositionTests(unittest.TestCase):
    def test_option_propagation_distinguishes_none_zero_and_signed_payloads(self):
        for first, second in ((None, None), (None, 0), (0, None), (-11, None)):
            self.assertEqual(corpus.both_values(first, second), 'missing\n')
        self.assertEqual(corpus.both_values(0, 0), 'value 0\n')
        self.assertEqual(corpus.both_values(-7, -12), 'value -9\n')

    def test_pipeline_oracle_short_circuits_at_first_failure(self):
        self.assertEqual(corpus.pipeline_trace(-1, -5), 'intake\nerror negative\n')
        self.assertEqual(corpus.pipeline_trace(4, 3), 'intake\nlimit\nerror oversized\n')
        self.assertEqual(corpus.pipeline_trace(4, 4), 'intake\nlimit\ncommit\nready 0\n')
        self.assertEqual(corpus.pipeline_trace(1, 4), 'intake\nlimit\ncommit\nready 3\n')

    def test_structured_error_fixtures_check_both_fields_and_zero_success(self):
        checked = {case['id']: case['expected']['stdout'] for case in corpus.payload_cases()}
        self.assertEqual(checked['typed_error_unicode_note'], 'error 7 बंद\n')
        self.assertEqual(checked['typed_error_emoji_note'], 'error -4 🧭\n')
        self.assertEqual(checked['typed_error_empty_note'], 'error 0 \n')
        self.assertEqual(checked['typed_result_zero'], 'accepted false\n')

    def test_byte_spans_and_scalar_columns_include_unicode_and_crlf(self):
        for case in corpus.diagnostic_cases()[::2]:
            with self.subTest(case=case['id']):
                source = case['source']
                observed = case['expected']
                self.assertEqual(observed['diagnostic_code'], 'E0021')
                for location, token in zip(
                    [observed['locations']['primary'], *observed['locations']['related']],
                    ['?', 'relay'], strict=True,
                ):
                    start, end = location['span']
                    data = source.encode('utf-8')
                    self.assertEqual(data[start:end].decode('utf-8'), token)
                    prefix = data[:start].decode('utf-8').split('\n')
                    self.assertEqual(location['start'], {'line': len(prefix), 'column': len(prefix[-1]) + 1})
        crlf_case = corpus.diagnostic_cases()[2]
        self.assertIn('\r\n', crlf_case['source'])
        self.assertIn('e\u0301', crlf_case['source'])

    def test_catalogue_is_unique_release_pinned_and_pending(self):
        rows, digest = corpus.check(corpus.DATA)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({case['id'] for case in cases}), 27)
        self.assertEqual(Counter(case['expected']['mode'] for case in cases),
                         {'exec_exact': 24, 'verify_diagnostic': 3})
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual(len({corpus.release.program(row, case)
                              for row in rows for case in row['cases']}), 27)
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})

    def test_canonical_gate_rejects_altered_and_oversize_files(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'not-canonical.jsonl'
            for data in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
