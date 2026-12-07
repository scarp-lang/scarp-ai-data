from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import radix_workflow_corpus as corpus


class RadixWorkflowTests(unittest.TestCase):
    def test_every_radix_round_trips_across_sign_and_large_boundaries(self):
        values = (0,1,-1,2**63-1,-(2**63),-(2**128+7),2**129-1,10**80)
        for base in range(2,37):
            for value in values:
                text = corpus.format_base(value,base)
                self.assertEqual(int(text,base),value)
                self.assertFalse(text.startswith(('00','-0')))
                self.assertEqual(text.lower(),text)

    def test_padding_retains_sign_and_never_truncates(self):
        self.assertEqual(corpus.padding_oracle('-11',2,16,4),'-0003')
        self.assertEqual(corpus.padding_oracle('-000',7,36,3),'000')
        self.assertEqual(corpus.padding_oracle('-11',16,2,2),'-10001')
        self.assertEqual(corpus.padding_oracle('0',2,2,0),'0')

    def test_residue_is_normalized_independent_of_input_radix_and_sign(self):
        for modulus in (1,2,5,97,12347):
            for value in (-10067,-modulus,-1,0,11230,10**42):
                for encoding in (2,16,27,36):
                    observed = corpus.remainder_oracle(corpus.format_base(value,encoding),encoding,modulus,13)
                    number = int(observed,13)
                    self.assertTrue(0 <= number < modulus)
                    self.assertEqual((value-number) % modulus,0)

    def test_join_uses_the_fixed_lower_width_and_signed_upper_value(self):
        self.assertEqual(corpus.join_oracle('-01','002',16,16),'-ffe')
        self.assertEqual(corpus.join_oracle('+10','00011',2,16),'43')
        self.assertEqual(corpus.join_oracle('-1','ZZZZZ',36,2),'-1')
        self.assertNotEqual(corpus.join_oracle('3','002',16,16),corpus.join_oracle('3','2',16,16))

    def test_canonical_and_pending_inventory(self):
        rows,digest = corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len({case['id'] for case in cases}),24)
        self.assertEqual(len({corpus.release.program(row,case) for row in rows for case in row['cases']}),24)
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
        with TemporaryDirectory() as directory:
            changed = Path(directory) / 'modified.jsonl'
            changed.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(changed)


if __name__ == '__main__':
    unittest.main()
