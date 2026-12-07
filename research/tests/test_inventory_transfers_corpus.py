from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import inventory_transfers_corpus as corpus


class InventoryTransferTests(unittest.TestCase):
    def test_all_small_single_requests_preserve_stock_and_exact_priority(self):
        capacity = 2
        for initial in product(range(capacity + 1), repeat=4):
            for source, target, quantity in product(range(-1, 5), range(-1, 5), range(-1, 4)):
                stock, [status] = corpus.oracle(initial, capacity, [(source, target, quantity)])
                self.assertEqual(sum(stock), sum(initial))
                self.assertTrue(all(0 <= value <= capacity for value in stock))
                changed = [index for index, (x, y) in enumerate(zip(initial, stock)) if x != y]
                if not 0 <= source < 4 or not 0 <= target < 4:
                    expected = 'invalid-bin'
                else:
                    criteria = (
                        (quantity <= 0, 'invalid-amount'),
                        (initial[source] < quantity, 'insufficient'),
                        (source == target, 'unchanged'),
                        (quantity > capacity - initial[target], 'full'),
                    )
                    expected = next((code for failed, code in criteria if failed), 'moved')
                self.assertEqual(status, expected)
                if status == 'moved':
                    self.assertEqual(changed, sorted((source, target)))
                    self.assertEqual(initial[source] - stock[source], quantity)
                    self.assertEqual(stock[target] - initial[target], quantity)
                else:
                    self.assertEqual(changed, [])

    def test_rejections_do_not_change_subsequent_available_stock(self):
        original = [corpus.HIGH, corpus.HIGH, 0, 0]
        stock, audit = corpus.oracle(original, corpus.HIGH,
                                    [(0, 1, 1), (0, 2, corpus.HIGH), (1, 2, 1)])
        self.assertEqual(stock, [0, corpus.HIGH, corpus.HIGH, 0])
        self.assertEqual(original, [corpus.HIGH, corpus.HIGH, 0, 0])
        self.assertEqual(audit, ['full', 'moved', 'full'])

    def test_candidate_pins_origin_and_does_not_self_certify(self):
        [row], digest = corpus.check(corpus.DATA)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual(len({case['id'] for case in row['cases']}), 15)
        self.assertEqual(row['compiler'], corpus.release.PIN)
        self.assertEqual(row['validation'], {'status': 'pending'})
        self.assertEqual(row['license_status'], 'pending_review')
        self.assertEqual(row['provenance']['source_references'], [
            {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
            for path, ref in corpus.PINNED_SOURCES.items()
        ])

    def test_rejects_corrupted_and_over_limit_input(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'input.jsonl'
            for changed in (corpus.DATA.read_bytes()[:-1], b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(changed)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
