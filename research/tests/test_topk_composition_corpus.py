import itertools
import json
from pathlib import Path
import tempfile
import unittest

import topk_composition_corpus as topk


class TopKCompositionTests(unittest.TestCase):
    def test_hand_selected_contract_boundaries(self):
        self.assertEqual(topk.absolute_winner([9, 4, 4, 10], 1, 2), 1)
        self.assertEqual(topk.absolute_winner([], 0, 0), -1)
        self.assertEqual(topk.unselected_at_cutoff([5, -0.0, 0.0, -0.0, -1], 2), 2)
        self.assertEqual(topk.rank_inside_k([8, 8, 3], 1, 1), -1)
        self.assertEqual(topk.rank_inside_k([8, 8, 3], 1, 2), 1)
        self.assertEqual(topk.margin([-8.0, -3.0, -4.5]), 1.5)
        self.assertEqual(topk.margin([1.0]), -1.0)
        self.assertEqual(topk.positive_in_prefix([0.0, -0.0, 1.0, -1.0], 4), 1)

    def test_shortlist_and_cutoff_match_position_count_identity(self):
        alphabet = [-2.0, -0.0, 0.0, 1.0]
        for n in range(5):
            for values in itertools.product(alphabet, repeat=n):
                # The rank of i is the count of strictly greater scores plus
                # earlier numerically equal scores, independent of sorting.
                expected = [
                    sum(x > score or (x == score and j < i)
                        for j, x in enumerate(values))
                    for i, score in enumerate(values)
                ]
                self.assertEqual(sorted(expected), list(range(n)))
                for count in range(n+1):
                    for i, position in enumerate(expected):
                        self.assertEqual(topk.rank_inside_k(values, i, count),
                                         position if position < count else -1)
                    cutoff_rank = count - 1
                    ties = 0
                    if cutoff_rank >= 0:
                        cutoff = values[expected.index(cutoff_rank)]
                        ties = sum(value == cutoff and expected[i] >= count
                                   for i, value in enumerate(values))
                    self.assertEqual(topk.unselected_at_cutoff(values, count), ties)
                    self.assertEqual(topk.positive_in_prefix(values, count),
                                     sum(x > 0 and expected[i] < count
                                         for i, x in enumerate(values)))

    def test_candidate_metadata_and_provenance_remain_explicit(self):
        records, digest = topk.check(topk.DATA)
        self.assertEqual(len(records), 5)
        self.assertEqual(sum(len(r['cases']) for r in records), 30)
        self.assertEqual(len({r['id'] for r in records}), 5)
        self.assertEqual(len(digest), 64)
        for r in records:
            self.assertEqual(r['compiler'], topk.release.PIN)
            self.assertEqual(r['license_status'], 'pending_review')
            self.assertEqual(r['validation'], {'status': 'pending'})
            self.assertEqual(r['intended_use'], 'training_candidate')
            self.assertEqual(len(r['provenance']['source_references']), 3)
            self.assertEqual(len({case['id'] for case in r['cases']}), len(r['cases']))

    def test_canonical_gate_rejects_changed_output_and_trailing_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'examples.jsonl'
            records = topk.generate()
            original = topk.release.bytes_for(records)
            path.write_bytes(original + b'\n')
            with self.assertRaisesRegex(ValueError, 'pinned generator'):
                topk.check(path)
            records[0]['cases'][0]['expected']['stdout'] = '999\n'
            path.write_bytes(topk.release.bytes_for(records))
            with self.assertRaisesRegex(ValueError, 'pinned generator'):
                topk.check(path)
            self.assertEqual(json.loads(original.splitlines()[0])['id'],
                             'scarp-v008-rank-absolute-winner')
