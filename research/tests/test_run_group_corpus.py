from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import run_group_corpus as corpus


class RunGroupCorpusTests(unittest.TestCase):
    def test_groups_match_transitions_and_prefix_differences(self):
        alphabet = tuple(product(('', 'a', 'é', 'é'), (False, True), (-1, 2)))
        for size in range(4):
            for events in product(alphabet, repeat=size):
                edges = [i for i, e in enumerate(events) if i == 0 or e[0] != events[i - 1][0]]
                counts, sums = [0], [0]
                for _, flag, number in events:
                    counts.append(counts[-1] + flag)
                    sums.append(sums[-1] + (number if flag else 0))
                expected = [(events[a][0], b - a, counts[b] - counts[a], sums[b] - sums[a])
                            for a, b in zip(edges, [*edges[1:], len(events)])]
                self.assertEqual(corpus.summaries(events), expected)

    def test_measurement_zero_and_signed_payloads_are_not_missing(self):
        events = [('key', False, corpus.HIGH), ('key', True, corpus.LOW), ('key', True, 0)]
        self.assertEqual(corpus.summaries(events), [('key', 3, 2, corpus.LOW)])
        self.assertEqual(corpus.summaries([('x', True, 1), ('y', False, 9), ('x', True, 1)]),
                         [('x', 1, 1, 1), ('y', 1, 0, 0), ('x', 1, 1, 1)])

    def test_inventory_has_pinned_provenance_and_no_promotion(self):
        [row], digest = corpus.check(corpus.DATA)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual(len({case['id'] for case in row['cases']}), 14)
        self.assertEqual(row['compiler'], corpus.release.PIN)
        self.assertEqual(row['license_status'], 'pending_review')
        self.assertEqual(row['validation'], {'status': 'pending'})
        self.assertEqual(row['provenance']['source_references'], [
            {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
            for path, ref in corpus.PINNED_SOURCES.items()
        ])

    def test_gate_rejects_augmented_input(self):
        with TemporaryDirectory() as path:
            changed = Path(path) / 'changed.jsonl'
            changed.write_bytes(corpus.DATA.read_bytes() + b'\n')
            with self.assertRaisesRegex(ValueError, 'canonical'):
                corpus.check(changed)


if __name__ == '__main__':
    unittest.main()
