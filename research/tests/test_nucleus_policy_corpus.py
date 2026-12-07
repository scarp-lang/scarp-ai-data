from fractions import Fraction
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import nucleus_policy_corpus as corpus


class NucleusPolicyCorpusTests(unittest.TestCase):
    def test_cutoff_is_minimal_in_stable_order_on_exact_dyadic_grid(self):
        for units in product(range(9), repeat=3):
            if sum(units) != 8:
                continue
            probabilities = tuple(p / 8 for p in units)
            for target in range(1, 9):
                actual = corpus.prefix(probabilities, target / 8)
                remaining = set(range(len(units)))
                mass, want = 0, []
                while remaining and (target == 8 or mass < target):
                    largest = max(units[i] for i in remaining)
                    first = min(i for i in remaining if units[i] == largest)
                    want.append(first)
                    mass += units[first]
                    remaining.remove(first)
                self.assertEqual(actual, tuple(want))

    def test_binary64_neighbors_change_exact_prefix_length(self):
        values = (0.25, 0.5, 0.25)
        self.assertEqual(corpus.prefix(values, 0.5), (1,))
        self.assertEqual(corpus.prefix(values, 0.5000000000000001), (1, 0))
        self.assertEqual(corpus.prefix(values, 0.75), (1, 0))
        self.assertEqual(corpus.prefix(values, 0.7500000000000001), (1, 0, 2))

    def test_full_mass_keeps_both_zero_signs_in_original_order(self):
        values = (0.0, 0.5, -0.0, 0.5)
        self.assertEqual(corpus.selection_output(values, 1.0),
                         '[integer: 1, 3, 0, 2]\n[0.5, 0.5, 0.0, -0.0]\n')
        self.assertEqual(corpus.selection_output(values, 0.9999999999999999),
                         '[integer: 1, 3]\n[0.5, 0.5]\n')

    def test_generator_only_uses_exact_normalized_probabilities(self):
        rows, _ = corpus.check(corpus.DATA)
        all_cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({case['id'] for case in all_cases}), 26)
        self.assertEqual(len({corpus.release.program(row, case)
                              for row in rows for case in row['cases']}), 26)
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
            for case in row['cases']:
                args = case['arguments']
                if 'probabilities' in args:
                    self.assertEqual(sum(Fraction(v) for v in args['probabilities']), 1)
                self.assertEqual(case['expected']['mode'], 'exec_exact')

    def test_nested_window_index_fixture_is_relative_without_editing_backing(self):
        case = corpus.window_cases()[0]
        self.assertEqual(case['expected']['stdout'],
                         '[integer: 1, 0]\n[0.5, 0.25]\n[9.0, 0.25, 0.5, 0.25, 7.0]\n')
        self.assertEqual(case['arguments']['start'], 1)

    def test_canonical_gate_rejects_source_changes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'altered.jsonl'
            for data in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
