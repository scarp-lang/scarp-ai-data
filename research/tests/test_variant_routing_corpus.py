from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import variant_routing_corpus as corpus


class VariantRoutingTests(unittest.TestCase):
    def test_nested_stock_payload_uses_signed_units_and_ignores_note(self):
        self.assertEqual(corpus.stock_oracle('Receipt', -13, 7), ('in', -91))
        self.assertEqual(corpus.stock_oracle('Receipt', 5, -8), ('in', -40))
        self.assertEqual(corpus.stock_oracle('Shipment', -4), ('out', 4))
        self.assertEqual(corpus.stock_oracle('Audit'), ('check', 0))

    def test_probe_ignores_middle_and_distinguishes_measured_zero(self):
        for middle in (-100000, 0, 1, 100000):
            self.assertEqual(corpus.probe_oracle('Measured', (7, middle, 7)), (True, 0))
            self.assertEqual(corpus.probe_oracle('Measured', (-1, middle, 2), -5), (True, -2))
        self.assertEqual(corpus.probe_oracle('NoData'), (False, 0))

    def test_wildcard_is_based_on_tag_not_value(self):
        for amount in (-4, -1, 0, 4):
            self.assertEqual(corpus.incident_oracle('Escalate', amount), amount)
            self.assertEqual(corpus.incident_oracle('RecordOnly', amount), -1)
        self.assertEqual(corpus.incident_oracle('Closed'), -1)

    def test_each_broken_match_has_paired_repair(self):
        repairs = corpus.generate()[-1]['cases']
        counts = Counter(case['expected']['diagnostic_code'] for case in repairs[::2])
        self.assertEqual(counts, {'E0076': 3, 'E0075': 1})
        for broken, fixed in zip(repairs[::2], repairs[1::2], strict=True):
            self.assertEqual(broken['id'].removesuffix('_broken'), fixed['id'].removesuffix('_fixed'))
            self.assertEqual(broken['expected']['mode'], 'verify_diagnostic')
            self.assertEqual(fixed['expected']['mode'], 'exec_exact')
            self.assertNotEqual(broken['source'], fixed['source'])
            self.assertTrue(fixed['expected']['stdout'].endswith('\n'))
            self.assertIn('new Selection::Deferred()', fixed['source'])

    def test_all_case_programs_are_unique_and_remain_pending(self):
        rows, digest = corpus.check(corpus.DATA)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows), 4)
        self.assertEqual(len(cases), 30)
        self.assertEqual(len({case['id'] for case in cases}), 30)
        self.assertEqual(len({corpus.release.program(row, case)
                              for row in rows for case in row['cases']}), 30)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['intended_use'], 'training_candidate')
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
            for cite in row['provenance']['source_references']:
                self.assertIn(corpus.release.PIN['commit'], cite['url'])
                self.assertRegex(cite['git_blob_sha'], r'^[0-9a-f]{40}$')

    def test_modified_and_oversize_generated_bytes_are_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.jsonl'
            for bad in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
