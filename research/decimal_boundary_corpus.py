"""Exact cross-scale decimal candidates pinned to the published Scarp alpha.1."""

from fractions import Fraction

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-decimal-boundaries.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/decimal.md': '706564b8cb8f7bdb244d9efaf662af6661b1c4a4',
    'tests/decimal_language.rs': '0d437b63b5963835bce0a3444eccbc037a1e11d8',
    'tests/decimal_cross_scale_differential.rs': 'f35809946c27fd57165f73defc52aa6e16f690eb',
}
MODES = ('half_even', 'half_up', 'toward_zero', 'away_from_zero')


def render(units, places):
    """Render scaled integer units, without introducing signed zero."""
    sign = '-' if units < 0 else ''
    digits = str(abs(units)).zfill(places + 1)
    if not places:
        return sign + digits
    return sign + digits[:-places] + '.' + digits[-places:]


def canonical(value):
    """Render an exactly representable rational with its minimal decimal scale."""
    scaled = Fraction(value)
    for places in range(19):
        if scaled.denominator == 1:
            units = scaled.numerator
            if abs(units) >= 10**28:
                raise ValueError('coefficient exceeds the release domain')
            return render(units, places)
        scaled *= 10
    raise ValueError('rational has no exact representation in the release domain')


def rounded_units(value, places, mode):
    """Decide rounding from integer remainder, independently of the interpreter."""
    if not 0 <= places <= 18 or mode not in MODES:
        raise ValueError('invalid places or mode')
    scaled = value * 10**places
    whole, left = divmod(abs(scaled.numerator), scaled.denominator)
    twice = left * 2
    den = scaled.denominator
    increment = (
        (mode == 'away_from_zero' and left != 0)
        or (mode == 'half_up' and twice >= den)
        or (mode == 'half_even' and (twice > den or (twice == den and whole % 2 != 0)))
    )
    return (-1 if scaled < 0 else 1) * (whole + increment)


def formats(value, places):
    amount = Fraction(value)
    return tuple(render(rounded_units(amount, places, mode), places) for mode in MODES)


def settle(amount, quantity, rebate, surcharge):
    subtotal = Fraction(amount) * quantity
    net = subtotal - Fraction(rebate)
    total = net + net * Fraction(surcharge)
    return canonical(total), render(rounded_units(total, 2, 'half_even'), 2)


def ordering(left, right):
    a, b = map(Fraction, (left, right))
    return a < b, a == b, a > b


def conversion(value):
    q = Fraction(value)
    if q.denominator != 1 or not -(2**63) <= q < 2**63:
        return ('outside', canonical(q))
    return ('inside', str(q.numerator))


def record(slug, title, contract, routine, params, fixtures, oracle, reference,
           sources=('docs/decimal.md', 'tests/decimal_language.rs')):
    cases = []
    for name, args in fixtures:
        expected = oracle(*args)
        invocation = f'{routine}(' + ', '.join(map(release.text, args)) + ')'
        if isinstance(expected, tuple):
            columns = ', '.join(f'result[{i}]' for i in range(len(expected)))
            harness = f'bind result = {invocation};\nprint({columns});\n'
            stdout = release.out(*expected)
        else:
            harness = f'print({invocation});\n'
            stdout = release.out(expected)
        cases.append(release.case(name, dict(zip(params, args, strict=True)), harness, stdout))
    row = release.record('decimal-' + slug, 'code_generation', title, contract,
                         'intermediate', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'decimal_boundary_corpus:v1',
        'source_references': [
            {'url': release.SOURCE + path, 'git_blob_sha': SOURCES[path]}
            for path in sources
        ],
    }
    return row


def generate():
    return [
        record(
            'canonical-display', 'Normalize exact decimal input to canonical text',
            'Parse the supplied valid decimal string and return canonical text, preserving every '
            'significant digit. Remove leading plus, unnecessary leading integer zeros, and '
            'trailing fractional zeros. Every spelling of zero becomes "0".',
            'canonical_display', ('value',), [
                ('decimal_zero_signed', ('-000.000',)),
                ('decimal_positive_padding', ('+000012.340000',)),
                ('decimal_negative_whole', ('-000077.0000',)),
                ('decimal_minimum_fraction', ('0.000000000000000001',)),
                ('decimal_full_coefficient', ('1234567890.012345678901234567',)),
                ('decimal_fraction_retains_internal_zeros', ('000.001000230000',)),
                ('decimal_canonical_limit_after_trim', ('9999999999999999999999999999.00',)),
            ], lambda value: canonical(Fraction(value)), '''
pure funcra canonical_display(value: string) -> string {
    return decimal_to_text(decimal(value));
}'''),
        record(
            'cross-scale-order', 'Compare exact values across scales without downcasting',
            'Return booleans for less-than, equality, and greater-than in that order. Compare '
            'numeric values, not text; neither operand may be rounded or converted to float.',
            'decimal_order', ('left', 'right'), [
                ('decimal_order_identical_value', ('+0012.200', '12.2')),
                ('decimal_order_wide_same_prefix', ('9999999999999999999999999998',
                                                     '9999999999999999999999999999')),
                ('decimal_order_wide_scale_mismatch', ('-9999999999999999999999999999',
                                                       '-0.000000000000000001')),
                ('decimal_order_small_negative', ('-0.000000000000000001', '0')),
                ('decimal_order_reverse_fraction', ('8.1', '8.099999999999999999')),
                ('decimal_order_negative_fraction', ('-8.1', '-8.099999999999999999')),
                ('decimal_order_signed_zero', ('-0.0000', '+0000.0')),
            ], ordering, '''
pure funcra decimal_order(left: string, right: string) -> tuple<boolean,boolean,boolean> {
    bind a = decimal(left);
    bind b = decimal(right);
    return (a < b, a == b, a > b);
}''', ('docs/decimal.md', 'tests/decimal_cross_scale_differential.rs')),
        record(
            'all-rounding-modes', 'Compare four rounding policies on the same amount',
            'Return exactly the requested number of display places using half-even, half-up, '
            'toward-zero, and away-from-zero, in that order. Half-up ties go away from zero. '
            'Suppress a minus sign on rounded zero.',
            'four_formats', ('value', 'places'), [
                ('decimal_round_positive_even_tie', ('2.345', 2)),
                ('decimal_round_negative_even_tie', ('-2.345', 2)),
                ('decimal_round_negative_odd_tie', ('-2.355', 2)),
                ('decimal_round_near_negative_zero', ('-0.004', 2)),
                ('decimal_round_carry_into_integer', ('999.995', 2)),
                ('decimal_round_exact_whole_scale', ('8.000', 0)),
                ('decimal_round_pad_to_maximum_scale', ('1.25', 18)),
                ('decimal_round_next_to_tie', ('-0.004999999999999999', 2)),
            ], formats, '''
pure funcra four_formats(value: string, places: integer) -> tuple<string,string,string,string> {
    bind n = decimal(value);
    return (decimal_format(n, places, "half_even"), decimal_format(n, places, "half_up"),
        decimal_format(n, places, "toward_zero"), decimal_format(n, places, "away_from_zero"));
}'''),
        record(
            'single-final-round', 'Apply the surcharge to the net subtotal before rounding',
            'Multiply the exact unit price by an integer quantity, subtract the exact rebate, '
            'then add the surcharge rate times that net subtotal. Return canonical exact total '
            'and two-place half-even display text. Do not round any intermediate operation.',
            'settlement', ('amount', 'quantity', 'rebate', 'surcharge'), [
                ('decimal_settle_no_intermediate_round', ('0.015', 3, '0', '0.10')),
                ('decimal_settle_rebate_before_surcharge', ('1.11', 2, '0.10', '0.25')),
                ('decimal_settle_negative_net', ('0.125', 1, '0.25', '0.08')),
                ('decimal_settle_zero_net', ('1.10', 2, '2.200', '0.70')),
                ('decimal_settle_fractional_surcharge', ('127.007', 11, '1.125', '0.075')),
                ('decimal_settle_round_to_zero', ('0.001', 3, '0.001', '0.5')),
                ('decimal_settle_large_integer_quantity', ('0.00000125', 987654321, '1.2', '0.1')),
            ], settle, '''
pure funcra settlement(amount: string, quantity: integer, rebate: string, surcharge: string)
    -> tuple<string,string> {
    bind net = decimal(amount) * decimal_from_integer(quantity) - decimal(rebate);
    bind total = net + net * decimal(surcharge);
    return (decimal_to_text(total), decimal_format(total, 2, "half_even"));
}'''),
        record(
            'terminating-division', 'Return exact text for terminating decimal quotients',
            'Divide two valid decimals when their quotient is exactly representable within 28 '
            'coefficient digits and 18 decimal places. Return canonical quotient text, without '
            'explicit rounding, even when terminating requires cancellation.',
            'exact_share', ('numerator', 'denominator'), [
                ('decimal_div_cancels_non_terminating_factor', ('1.05', '0.21')),
                ('decimal_div_smallest_exact_quotient', ('0.000000000000000125', '125')),
                ('decimal_div_negative_by_fraction', ('-7', '0.125')),
                ('decimal_div_two_negatives', ('-40', '-3.2')),
                ('decimal_div_zero_by_negative', ('0', '-0.0001')),
                ('decimal_div_thirty_second', ('1', '32')),
                ('decimal_div_scale_cancellation', ('0.00045', '0.0012')),
            ], lambda a, b: canonical(Fraction(a) / Fraction(b)), '''
pure funcra exact_share(numerator: string, denominator: string) -> string {
    return decimal_to_text(decimal(numerator) / decimal(denominator));
}'''),
        record(
            'guarded-integer-conversion', 'Convert only whole decimals within signed i64 bounds',
            'Return ("inside", integer text) if the decimal is an in-range exact signed 64-bit '
            'integer. Otherwise return ("outside", canonical decimal text) without triggering '
            'an inexact or out-of-range conversion.',
            'guarded_integer', ('value',), [
                ('decimal_convert_i64_min', ('-9223372036854775808.0',)),
                ('decimal_convert_i64_max', ('9223372036854775807',)),
                ('decimal_convert_below_min', ('-9223372036854775809',)),
                ('decimal_convert_above_max', ('9223372036854775808',)),
                ('decimal_convert_fraction_significant', ('7.000000000000000001',)),
                ('decimal_convert_exact_negative_whole', ('-007.0000',)),
                ('decimal_convert_negative_fraction', ('-0.0001',)),
                ('decimal_convert_zero', ('-000.0',)),
            ], conversion, '''
pure funcra guarded_integer(value: string) -> tuple<string,string> {
    bind n = decimal(value);
    bind whole = decimal_round(n, 0, "toward_zero");
    if (n != whole) or (whole < -9223372036854775808d) or (whole > 9223372036854775807d) {
        return ("outside", decimal_to_text(n));
    }
    return ("inside", decimal_to_text(decimal_from_integer(decimal_to_integer(n))));
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('decimal boundary corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
