from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import retry_timeline_corpus as corpus


class RetryTimelineTests(unittest.TestCase):
    def test_closed_schedule_matches_iterative_model_for_small_tapes(self):
        for outcomes in product(range(3), repeat=4):
            for cap, deadline, limit in product(range(5), range(7), range(6)):
                for delay in range(cap + 1):
                    at, gap = 0, delay
                    planned = []
                    state = 'attempt-limit' if limit <= len(outcomes) else 'input-ended'
                    for outcome in outcomes[:limit]:
                        if deadline < at:
                            state = 'deadline'
                            break
                        planned.append(at)
                        if outcome != 1:
                            state = ('success', 'transient', 'permanent')[outcome]
                            break
                        at += gap
                        gap = min(cap, gap * 2)
                    self.assertEqual(corpus.oracle(outcomes, delay, cap, deadline, limit), (planned, state))

    def test_maximum_deadline_and_intermediate_overflow_are_distinct(self):
        high = corpus.HIGH
        self.assertEqual(corpus.oracle([1, 1, 0], high, high, high, 4), ([0, high], 'deadline'))
        self.assertEqual(corpus.oracle([1, 0], high, high, high, 4), ([0, high], 'success'))
        self.assertEqual(corpus.oracle([1, 1, 0], high // 2 + 1, high, high, 4),
                         ([0, high // 2 + 1], 'deadline'))

    def test_canonical_pinned_candidate_and_ids(self):
        [row], digest = corpus.check(corpus.DATA)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual(len({case['id'] for case in row['cases']}), 16)
        self.assertEqual(row['compiler'], corpus.release.PIN)
        self.assertEqual(row['validation'], {'status': 'pending'})
        self.assertEqual(row['license_status'], 'pending_review')
        self.assertEqual(row['provenance']['source_references'], [
            {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
            for path, ref in corpus.PINNED_SOURCES.items()
        ])

    def test_noncanonical_and_oversized_input_are_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'wrong.jsonl'
            for content in (corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(content)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
