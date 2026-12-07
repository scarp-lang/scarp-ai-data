from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import module_corpus
import nominal_module_corpus as corpus


class NominalModuleCorpusTests(unittest.TestCase):
    def test_canonical_aliases_share_identity_but_file_names_do_not(self):
        fixtures = corpus.aliases()
        first = fixtures[0]
        self.assertIn('import "types/measure.srp" as decl;',first['files']['main.srp'])
        self.assertIn('import "./types/measure.srp" as spare;',first['files']['main.srp'])
        self.assertEqual(first['expected']['stdout'],'12\n')
        different = fixtures[-1]
        self.assertEqual(different['files']['types/measure.srp'],different['files']['types/duplicate.srp'])
        self.assertEqual(different['expected']['diagnostic_code'],'E0015')

    def test_same_basename_and_unexported_member_are_distinct_issues(self):
        good, *_, wrong_origin, missing_type = corpus.relative_types()
        self.assertEqual(good['files']['catalog/types.srp'],good['files']['types.srp'])
        self.assertEqual(good['expected']['stdout'],'17\n')
        self.assertEqual(wrong_origin['expected']['diagnostic_code'],'E0015')
        self.assertEqual(missing_type['expected']['diagnostic_code'],'E0071')
        self.assertEqual(missing_type['expected']['primary_source'],'main.srp')

    def test_private_export_repairs_keep_first_type_private(self):
        cases = corpus.privacy()
        for broken,repaired in zip(cases[::2],cases[1::2],strict=True):
            self.assertEqual(broken['expected']['diagnostic_code'],'E0041')
            self.assertEqual(broken['expected']['primary_source'],'records/vault.srp')
            self.assertEqual(repaired['expected']['exit_code'],0)
            first_line = repaired['files']['records/vault.srp'].splitlines()[0]
            self.assertTrue(first_line.startswith('record '))
            self.assertNotIn('pub',first_line)

    def test_public_variant_nullary_case_and_foreign_type(self):
        _,_,missing,wrong = corpus.exported_variants()
        self.assertEqual(missing['expected']['stdout'],'-1\n')
        self.assertEqual(wrong['expected']['diagnostic_code'],'E0015')
        self.assertIn('other.Packet::Missing()',wrong['files']['main.srp'])

    def test_canonical_inventory_uses_distinct_rooted_graphs(self):
        rows,digest = module_corpus.check(corpus.DATA,corpus.generate)
        cases=[case for row in rows for case in row['cases']]
        self.assertEqual(len(rows),4)
        self.assertEqual(len({module_corpus.graph_digest(case) for case in cases}),19)
        self.assertEqual(Counter(case['expected']['mode'] for case in cases),
                         {'exec_exact':12,'verify_diagnostic':7})
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')
        with TemporaryDirectory() as directory:
            edited=Path(directory)/'edited.jsonl'
            edited.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                module_corpus.check(edited,corpus.generate)


if __name__ == '__main__':
    unittest.main()
