from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import interval_lifecycle_corpus as corpus


def points(spans):
    return {n for lo, hi in spans for n in range(lo, hi)}


def canonical(spans):
    return all(lo < hi for lo, hi in spans) and all(
        left[1] < right[0] for left, right in zip(spans, spans[1:])
    )


class IntervalLifecycleTests(unittest.TestCase):
    def test_endpoint_sweep_matches_expanded_membership(self):
        options = [(lo, hi) for lo in range(-4, 5) for hi in range(lo, 5)]
        for sample in combinations(options, 3):
            result = corpus.union_oracle(sample)
            self.assertTrue(canonical(result))
            self.assertEqual(points(result), points(sample))
        self.assertEqual(corpus.union_oracle([(corpus.LOW, 0), (0, corpus.HIGH)]),
                         [(corpus.LOW, corpus.HIGH)])

    def test_pairwise_intersection_matches_independent_membership(self):
        intervals = [(lo, hi) for lo in range(-3, 3) for hi in range(lo + 1, 4)]
        samples = [corpus.union_oracle(spans) for spans in combinations(intervals, 2)]
        for left, right in product(samples, repeat=2):
            result = corpus.intersection_oracle(left, right)
            self.assertTrue(canonical(result))
            self.assertEqual(points(result), points(left) & points(right))

    def test_partition_subtraction_retains_canonical_order_and_exact_membership(self):
        input_ranges = [(-5, -1), (0, 4), (6, 8)]
        for lo in range(-8, 10):
            for hi in range(lo, 10):
                original = input_ranges.copy()
                result = corpus.subtract_oracle(input_ranges, lo, hi)
                self.assertTrue(canonical(result))
                self.assertEqual(points(result), points(input_ranges) - set(range(lo, hi)))
                self.assertEqual(input_ranges, original)
        self.assertEqual(corpus.subtract_oracle([(corpus.LOW, corpus.HIGH)], -1, 1),
                         [(corpus.LOW, -1), (1, corpus.HIGH)])

    def test_in_scope_canonical_inventory_and_source_pin(self):
        rows, digest = corpus.check(corpus.DATA)
        self.assertEqual([len(row['cases']) for row in rows], [10, 9, 10])
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        cases = {case['id'] for row in rows for case in row['cases']}
        self.assertEqual(len(cases), 29)
        for row in rows:
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['provenance']['source_references'], [
                {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
                for path, ref in corpus.PINNED_SOURCES.items()
            ])
            self.assertTrue(all(case['expected']['mode'] == 'exec_exact' for case in row['cases']))

    def test_gate_rejects_noncanonical_or_overlong_input(self):
        with TemporaryDirectory() as path:
            check_path = Path(path) / 'input.jsonl'
            for contents in (corpus.DATA.read_bytes() + b'\n', b' ' * (corpus.MAX_BYTES + 1)):
                check_path.write_bytes(contents)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(check_path)


if __name__ == '__main__':
    unittest.main()
