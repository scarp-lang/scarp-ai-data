from collections import Counter
from decimal import Decimal, localcontext, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import decimal_boundary_corpus as corpus


class DecimalBoundaryCorpusTests(unittest.TestCase):
    def test_rounding_model_agrees_with_independent_decimal_quantize(self):
        independent_modes = (ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_DOWN, ROUND_UP)
        with localcontext() as context:
            context.prec = 50
            for places in (0, 1, 2, 8, 17, 18):
                quantum = Decimal(1).scaleb(-places)
                for coefficient in range(-195, 196):
                    value = Decimal(coefficient).scaleb(-min(18, places + 1))
                    expected = []
                    for mode in independent_modes:
                        rounded = value.quantize(quantum, rounding=mode)
                        expected.append(format(rounded.copy_abs() if rounded.is_zero() else rounded, 'f'))
                    self.assertEqual(corpus.formats(format(value, 'f'), places), tuple(expected),
                                     (coefficient, places))

    def test_minimal_scale_inverts_each_exact_value(self):
        for scale in range(19):
            for units in (-12340, -100, -1, 0, 1, 110, 12340, 10**28 - 1):
                with self.subTest(scale=scale, units=units):
                    value = Fraction(units, 10**scale)
                    text = corpus.canonical(value)
                    self.assertEqual(Fraction(text), value)
                    if '.' in text:
                        self.assertFalse(text.endswith('0'))
                    self.assertFalse(text.startswith('-0.') and value == 0)
        for outside in (Fraction(1, 3), Fraction(1, 10**19), Fraction(10**28)):
            with self.assertRaises(ValueError):
                corpus.canonical(outside)

    def test_terminating_division_uses_a_reduced_rational(self):
        for numerator, denominator, expected in (
            ('1.05', '0.21', '5'),
            ('0.000000000000000125', '125', '0.000000000000000001'),
            ('0.00045', '0.0012', '0.375'),
        ):
            result = corpus.canonical(Fraction(numerator) / Fraction(denominator))
            self.assertEqual(result, expected)

    def test_settlement_discriminates_early_rounding_and_wrong_tax_basis(self):
        # Early rounding maps each 0.015 unit to 0.02, giving a different final 0.07.
        self.assertEqual(corpus.settle('0.015', 3, '0', '0.10'), ('0.0495', '0.05'))
        # Taxing the gross subtotal would return 2.675 instead of 2.65.
        self.assertEqual(corpus.settle('1.11', 2, '0.10', '0.25'), ('2.65', '2.65'))
        self.assertEqual(corpus.settle('0.125', 1, '0.25', '0.08'), ('-0.135', '-0.14'))

    def test_conversion_distinguishes_nearby_i64_and_non_whole_values(self):
        for value, outcome in (
            ('-9223372036854775808.00', ('inside', '-9223372036854775808')),
            ('9223372036854775807.00', ('inside', '9223372036854775807')),
            ('-9223372036854775809', ('outside', '-9223372036854775809')),
            ('9223372036854775808', ('outside', '9223372036854775808')),
            ('7.000000000000000001', ('outside', '7.000000000000000001')),
        ):
            self.assertEqual(corpus.conversion(value), outcome)

    def test_case_inventory_and_training_status_are_pinned(self):
        rows, digest = corpus.check(corpus.DATA)
        self.assertEqual(Counter(len(row['cases']) for row in rows), {7: 4, 8: 2})
        self.assertEqual(len({row['id'] for row in rows}), 6)
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}), 44)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['intended_use'], 'training_candidate')
            self.assertEqual(row['provenance']['oracle'], 'decimal_boundary_corpus:v1')
            self.assertEqual(len(row['provenance']['source_references']), 2)

    def test_gate_rejects_changed_or_oversized_data(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'candidate.jsonl'
            for broken in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(broken)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
