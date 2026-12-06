import json
from pathlib import Path
import tempfile
import unittest

import raw_text_migration_corpus as corpus


class RawTextMigrationCorpusTests(unittest.TestCase):
    def test_encoder_retains_unicode_without_normalizing(self):
        self.assertEqual(corpus.ordinary('e\u0301 🌍 "é"'),'"e\u0301 🌍 \\"é\\""')
        self.assertNotEqual(corpus.ordinary('e\u0301'),corpus.ordinary('é'))

    def test_encoder_represents_literal_escape_markers_and_nuls(self):
        self.assertEqual(corpus.ordinary('C:\\new\\q'),'"C:\\\\new\\\\q"')
        self.assertEqual(corpus.ordinary('\r\n\x00\t\x08'),'"\\r\\n\\u{0}\\t\\u{8}"')
        # JSON's short escapes for these controls are not Scarp spellings.
        self.assertNotEqual(corpus.ordinary('\x08\x0c'),json.dumps('\x08\x0c'))

    def test_version_boundary_selects_original_hash_byte(self):
        rows,_ = corpus.check(corpus.DATA)
        case=next(case for row in rows for case in row['cases']
                  if case['id']=='fenced_before_upgrade')
        primary=case['expected']['locations']['primary']
        start,end=primary['span']
        self.assertEqual(case['source'].encode()[start:end],b'#')
        self.assertEqual(primary['start'],{'line':2,'column':8})
        self.assertEqual(primary['end'],{'line':2,'column':9})
        self.assertEqual(case['expected']['diagnostic_code'],'E0001')

    def test_case_inventory_and_release_status_are_explicit(self):
        rows,digest=corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertRegex(digest,r'^[0-9a-f]{64}$')
        cases=[case for row in rows for case in row['cases']]
        self.assertEqual(len({case['id'] for case in cases}),15)
        self.assertEqual(sum('diagnostic_code' in case['expected'] for case in cases),3)
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')

    def test_check_rejects_mutated_output(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'mutated.jsonl'
            p.write_bytes(corpus.DATA.read_bytes().replace(b'fenced_before_upgrade',b'changed'))
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(p)


if __name__=='__main__':
    unittest.main()
