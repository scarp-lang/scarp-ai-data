from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import input_boundary_corpus as corpus


class InputBoundaryCorpusTests(unittest.TestCase):
    def test_framing_strips_only_cr_immediately_before_lf(self):
        vectors=(
            ('',[]), ('\n',['']), ('\r\n',['']), ('\r',['\r']),
            ('A\r\r\nB\r',['A\r','B\r']), ('0\n\0',['0','\0']),
            ('é\n🌍',['é','🌍']),
        )
        for payload,expected in vectors:
            with self.subTest(payload=payload):
                self.assertEqual(corpus.logical_lines(payload),expected)

    def test_read_presence_and_scalar_metadata_are_distinct(self):
        self.assertEqual(corpus.inventory('\r\nठ😀'),
                         'true 0 0 -1\ntrue 2 7 128512\nfalse 0 0 -1\n')
        self.assertEqual(corpus.inventory('input\r'),
                         'true 6 6 13\nfalse 0 0 -1\nfalse 0 0 -1\n')

    def test_fallback_does_not_replace_blank_or_nul(self):
        self.assertEqual(corpus.fallbacks('\n\0'),'\n\0\nthird-default\n')
        self.assertEqual(corpus.fallbacks(''),'first-default\nsecond-default\nthird-default\n')

    def test_raw_input_limits_and_immediate_prompt_results(self):
        limits={item['id']:item['expected'] for item in corpus.quota_cases()}
        self.assertEqual(limits['input_quota_below_crlf']['token'],'E0058')
        self.assertEqual(limits['input_quota_total_cannot_probe_eof']['stdout'],'')
        self.assertEqual(limits['input_quota_exact_crlf']['stdout'],'queued\né\n')
        self.assertEqual(limits['input_quota_two_eof_reads_fit']['stdout'],'queued\nempty\nnext\n')
        prompts={item['id']:item['expected'] for item in corpus.prompt_cases()}
        self.assertEqual(prompts['input_prompt_exact_decimal']['stdout'],'Price ₹: buffered before input\n1.25\n')
        self.assertEqual(prompts['input_prompt_decimal_rejects_float_exponent']['stdout'],'Price ₹: ')
        self.assertEqual(prompts['input_prompt_decimal_rejects_float_exponent']['token'],'E0068')
        self.assertEqual(prompts['input_prompt_immediate_eof']['stdout'],'Amount: ')

    def test_catalogue_is_bounded_and_pending(self):
        rows,digest=corpus.checked(corpus.DATA)
        cases=[case for row in rows for case in row['cases']]
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for case in cases}),27)
        self.assertEqual(Counter(case['expected']['exit_code'] for case in cases),{0:19,1:8})
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')
        for case in cases:
            self.assertEqual(set(case['files']),{'main.srp'})
            self.assertEqual(case['args'][0],'exec')
            self.assertEqual(case['args'][-2:],['--','main.srp'])
        with TemporaryDirectory() as directory:
            path=Path(directory)/'edited.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.checked(path)


if __name__ == '__main__':
    unittest.main()
