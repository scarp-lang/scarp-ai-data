from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import product
import unittest

import fixed_storage_corpus as corpus


class FixedStorageCorpusTests(unittest.TestCase):
    def test_exhaustive_i8_arithmetic_policies_match_byte_model(self):
        for a, b in product(range(-128, 128), repeat=2):
            result = a + b
            wrapped = int.from_bytes(bytes((result & 0xFF,)), signed=True)
            overflow = result != wrapped
            saturated = (-128 if result < 0 else 127) if overflow else result
            self.assertEqual(corpus.policies(result, 8, signed=True), (wrapped, saturated, overflow))

    def test_exhaustive_i8_right_shifts_and_rotates_use_the_declared_width(self):
        for value, n in product(range(-128, 128), range(8)):
            bits = f'{value & 255:08b}'
            left, arithmetic, logical, rotating, ones = corpus.shift_oracle(value, n)
            expected_rotate = int(bits[n:] + bits[:n], 2)
            self.assertEqual(rotating, int.from_bytes(bytes((expected_rotate,)), signed=True))
            self.assertEqual(left & 255, int((bits[n:] + '0' * n), 2))
            self.assertEqual(arithmetic, value // (2**n))
            self.assertEqual(logical & 255, int('0' * n + bits[:8-n], 2))
            self.assertEqual(ones, bits.count('1'))

    def test_unsigned_flags_are_distinct_at_zero_and_high_boundary(self):
        self.assertEqual(corpus.policies(-1, 16, signed=False), (65535, 0, True))
        self.assertEqual(corpus.policies(65535, 16, signed=False), (65535, 65535, False))
        self.assertEqual(corpus.policies(65536, 16, signed=False), (0, 65535, True))

    def test_u128_text_keeps_high_bits_without_intermediate_i64(self):
        self.assertEqual(corpus.wide_oracle(str(1 << 127), 1), (1 << 127, 1, 1, 0))
        self.assertEqual(corpus.wide_oracle(str(1 << 64), 64), (1 << 64, 1, 1, 63))
        self.assertEqual(corpus.wide_oracle('0', 127), (0, 0, 0, 128))

    def test_pinned_candidate_inventory_and_real_repairs(self):
        rows, digest = corpus.check(corpus.DATA)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len(rows), 5)
        self.assertEqual(len({case['id'] for case in cases}), 33)
        self.assertEqual(Counter(case['expected']['mode'] for case in cases),
                         {'exec_exact': 30, 'verify_diagnostic': 3})
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['license_status'], 'pending_review')
        for broken, fixed in zip(rows[-1]['cases'][::2], rows[-1]['cases'][1::2], strict=True):
            self.assertEqual(broken['expected'], corpus.release.failure('E0015'))
            self.assertNotEqual(broken['source'], fixed['source'])

    def test_canonical_gate_rejects_changes_and_excessive_input(self):
        with TemporaryDirectory() as directory:
            p = Path(directory) / 'wrong.jsonl'
            for content in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                p.write_bytes(content)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(p)


if __name__ == '__main__':
    unittest.main()
