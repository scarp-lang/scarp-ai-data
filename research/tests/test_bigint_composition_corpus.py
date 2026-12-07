from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import bigint_composition_corpus as corpus


class BigintCompositionTests(unittest.TestCase):
    def test_integer_cube_crosses_signed_bounds_asymmetrically(self):
        self.assertLessEqual(corpus.cube(2097151), corpus.MAX_I64)
        self.assertEqual(corpus.cube(2097152), corpus.MAX_I64 + 1)
        self.assertEqual(corpus.cube(-2097152), corpus.MIN_I64)
        self.assertLess(corpus.cube(-2097153), corpus.MIN_I64)
        self.assertEqual(corpus.cube(corpus.MIN_I64), -(1 << 189))

    def test_text_cube_preserves_sign_and_does_not_narrow(self):
        for text in ('00123', '9223372036854775808', '765333882121588421191120044133337'):
            with self.subTest(text=text):
                magnitude = int(text)
                self.assertEqual(corpus.cube('+' + text), magnitude * (magnitude * magnitude))
                self.assertEqual(corpus.cube('-' + text), -corpus.cube(text))
        self.assertEqual(corpus.cube('-0000'), 0)

    def test_finite_difference_oracle_against_direct_cubes(self):
        for n in (*range(-250, 251), corpus.MIN_I64, corpus.MAX_I64):
            with self.subTest(n=n):
                self.assertEqual(corpus.adjacent_delta(n), (n + 1)**3 - n**3)

    def test_expanded_oracle_matches_horner_over_signed_inputs_and_coefficients(self):
        for n in (corpus.MIN_I64, -13, -1, 0, 1, 17, corpus.MAX_I64, 1 << 110):
            for coeffs in ((0, 0, 0, 0), (1, -2, 3, -4),
                           (corpus.MAX_I64, corpus.MAX_I64, corpus.MIN_I64, corpus.MIN_I64)):
                result = 0
                for c in coeffs:
                    result = result * n + c
                self.assertEqual(corpus.cubic_value(str(n), coeffs), result)

    def test_expected_modes_and_pending_publication(self):
        rows, digest = corpus.check(corpus.DATA)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows), 5)
        self.assertEqual(Counter(case['expected']['mode'] for case in cases),
                         {'exec_exact': 32, 'verify_diagnostic': 3})
        self.assertEqual(len({case['id'] for case in cases}), 35)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['intended_use'], 'training_candidate')
            for cite in row['provenance']['source_references']:
                self.assertIn(corpus.release.PIN['commit'], cite['url'])
                self.assertRegex(cite['git_blob_sha'], r'^[0-9a-f]{40}$')

    def test_repair_separates_overflow_from_static_type_errors(self):
        row = corpus.generate()[-1]
        self.assertEqual(row['category'], 'diagnostic_repair')
        cases = {case['id']: case for case in row['cases']}
        self.assertNotIn('repair_cast_after_cube_broken', cases)
        for name in ('repair_machine_signature', 'repair_text_constructor_integer', 'repair_mixed_types'):
            broken = cases[name + '_broken']
            fixed = cases[name]
            self.assertEqual(broken['expected'], corpus.release.failure('E0015'))
            self.assertEqual(broken['source'].strip(), fixed['arguments']['original_source'])
            self.assertNotEqual(broken['source'].strip(), fixed['source'].strip())
            self.assertEqual(fixed['expected']['mode'], 'exec_exact')

    def test_modified_generated_content_is_rejected(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / 'test.jsonl'
            for bad in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                file.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(file)


if __name__ == '__main__':
    unittest.main()
