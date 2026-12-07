from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import loop_range_corpus as corpus


class LoopRangeCorpusTests(unittest.TestCase):
    def test_filtered_grid_matches_small_step_model(self):
        for rows, columns, stop, modulus in product(range(6), range(6), range(7), range(1, 6)):
            visited = cells = score = 0
            for i in range(rows):
                if not i % 2:
                    continue
                visited += 1
                j = 0
                while j < columns:
                    if j == stop:
                        break
                    if (i + j) % modulus:
                        cells += 1
                        score += 100 * i + j
                    j += 1
            self.assertEqual(corpus.grid_oracle(rows, columns, stop, modulus),
                             (visited, cells, score))

    def test_binary_text_oracle_matches_divmod_progress(self):
        for n, goal in product(range(256), range(1, 10)):
            rest, positions, ones = n, 0, 0
            while rest and ones < goal:
                rest, bit = divmod(rest, 2)
                positions += 1
                ones += bit
            self.assertEqual(corpus.binary_prefix_oracle(n, goal), (positions, ones, rest))
        self.assertEqual(corpus.binary_prefix_oracle(corpus.MAX_INTEGER, 1),
                         (1, 1, 2**62 - 1))
        self.assertEqual(corpus.binary_prefix_oracle(corpus.MAX_INTEGER, 63), (63, 63, 0))

    def test_loop_count_formula_matches_enumerated_indices_and_guard(self):
        for start, decrement in product(range(30), range(1, 15)):
            self.assertEqual(corpus.loop_bounds_oracle(start, decrement),
                             (len(range(start)), sum(range(start)),
                              len(range(start, 0, -decrement))))

    def test_inventory_pins_original_unpromoted_examples_and_diagnostics(self):
        rows, digest = corpus.check(corpus.DATA)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({case['id'] for case in cases}), 33)
        self.assertEqual(Counter(case['expected']['mode'] for case in cases),
                         {'exec_exact': 30, 'verify_diagnostic': 3})
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['provenance']['oracle'], 'loop_range_corpus:v1')
            self.assertEqual(row['provenance']['source_references'], [
                {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
                for path, ref in corpus.PINNED_SOURCES.items()
            ])
        failures = [case['expected']['diagnostic_code'] for case in cases
                    if case['expected']['mode'] == 'verify_diagnostic']
        self.assertEqual(failures, ['E0013', 'E0016', 'E0013'])

    def test_canonical_gate_rejects_edit_extra_blank_line_and_oversize(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'not-canonical.jsonl'
            original = corpus.DATA.read_bytes()
            for content in (original.replace(b'loop-range-', b'loop-WRONG-', 1),
                            original + b'\n', b' ' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(content)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
