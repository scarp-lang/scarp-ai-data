from math import copysign
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import scalar_workflow_corpus as corpus


class ScalarWorkflowTests(unittest.TestCase):
    def test_utf8_offsets_are_byte_counts_not_scalars_or_graphemes(self):
        self.assertEqual(corpus.scalar_table('aéक🧪'), '4 10\n0 0 97\n1 1 233\n2 3 2325\n3 6 129514\n')
        self.assertEqual(corpus.scalar_table(''), '0 0\n')
        self.assertTrue(corpus.scalar_table('👩‍🔬').startswith('3 11\n'))

    def test_generated_offsets_recover_exact_scalar_utf8_bytes(self):
        words = ('aéक🧪','e\u0301\U00010000','\0\r\n','\x7f\u0080\u07ff\u0800\uffff')
        for text in words:
            pieces = text.encode('utf-8')
            rows = [tuple(map(int, line.split())) for line in corpus.scalar_table(text).splitlines()[1:]]
            self.assertEqual([index for index,_,_ in rows],list(range(len(text))))
            for offset,(_,start,codepoint) in enumerate(rows):
                end = rows[offset+1][1] if offset+1 < len(rows) else len(pieces)
                self.assertEqual(pieces[start:end].decode('utf-8'),chr(codepoint))

    def test_trim_keeps_control_separator_bom_zero_width_space_and_interior(self):
        self.assertEqual(corpus.trimmed('\u2000\u0085hello\u3000'),'hello')
        self.assertEqual(corpus.trimmed(' \x1f\ufeffa\u2003b\u200b\n'),'\x1f\ufeffa\u2003b\u200b')
        self.assertEqual(corpus.trimmed_metrics('\u2000é🌍\t'),'2 6\né🌍\n')

    def test_counter_default_does_not_replace_zero(self):
        self.assertEqual(corpus.optional_counter('\u3000\u2000',-19),'-19\n')
        self.assertEqual(corpus.optional_counter('\u2003-00000',-19),'0\n')
        self.assertEqual(corpus.optional_counter(' +9223372036854775807\t',0),'9223372036854775807\n')

    def test_halfway_and_signed_underflow_are_explicit_binary64_cases(self):
        self.assertEqual(corpus.float_roundtrip('9007199254740993'),'9007199254740992.0\n')
        self.assertEqual(corpus.float_roundtrip('9007199254740995'),'9007199254740996.0\n')
        self.assertEqual(corpus.float_roundtrip('-1e-400'),'-0.0\n')
        self.assertEqual(copysign(1.0,float(corpus.float_roundtrip('-1e-400'))),-1.0)

    def test_pending_canonical_distinct_inventory(self):
        rows,digest = corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}),25)
        self.assertEqual(len({corpus.release.program(row,case) for row in rows for case in row['cases']}),25)
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
        with TemporaryDirectory() as directory:
            p=Path(directory)/'changed.jsonl'
            p.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(p)


if __name__ == '__main__':
    unittest.main()
