"""Fixed-width integer policies, bit patterns, and exact widening for alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-fixed-storage.jsonl'
MAX_BYTES = 64 * 1024
DOC = 'docs/fixed-width-integers.md'
BLOB = '2baf320691a02e80363fe4b991898ad90f97cdd0'


def bounds(width, *, signed):
    return (-(1 << (width - 1)), (1 << (width - 1)) - 1) if signed else (0, (1 << width) - 1)


def storage(value, width, *, signed):
    modulus = 1 << width
    return ((value - bounds(width, signed=signed)[0]) % modulus
            + bounds(width, signed=signed)[0])


def policies(value, width, *, signed):
    lo, hi = bounds(width, signed=signed)
    wrapped = storage(value, width, signed=signed)
    return wrapped, max(lo, min(value, hi)), not lo <= value <= hi


def rotate(raw, count, width):
    modulus = 1 << width
    return ((raw << count) | (raw >> (width - count))) % modulus


def shift_oracle(value, count):
    raw = value % 256
    return (storage(value << count, 8, signed=True), value >> count,
            storage(raw >> count, 8, signed=True), storage(rotate(raw, count, 8), 8, signed=True),
            raw.bit_count())


def wide_oracle(decimal, count):
    number = int(decimal)
    return number, rotate(number, count, 128), number.bit_count(), 128 - number.bit_length()


def row(slug, category, title, contract, cases, reference=None):
    record = release.record('fixed-storage-' + slug, category, title, contract,
                            'intermediate', [], cases, reference)
    record['provenance'] = {'kind': 'original_generated', 'oracle': 'fixed_storage_corpus:v1',
                            'source_references': [{'url': release.SOURCE + DOC, 'git_blob_sha': BLOB}]}
    return record


def case(label, function, parameters, operands, expected):
    arg_text = ', '.join(map(release.text, operands))
    return release.case(label, dict(zip(parameters, operands, strict=True)),
                        f'{function}({arg_text});\n', release.out(*expected))


def addition_cases():
    fixtures = (
        ('fixed_i8_high_wrap', 127, 1), ('fixed_i8_low_wrap', -128, -1),
        ('fixed_i8_safe_opposite_sign', -128, 127), ('fixed_i8_exact_high_endpoint', 64, 63),
        ('fixed_i8_exact_low_endpoint', -64, -64), ('fixed_i8_signed_zero', 0, -1),
        ('fixed_i8_double_negative_min', -128, -128),
    )
    cases = []
    for label, a, b in fixtures:
        wrap, sat, overflow = policies(a + b, 8, signed=True)
        cases.append(case(label, 'signed_add', ('left', 'right'), (a, b), (wrap, sat, wrap, overflow)))
    return cases


def unsigned_cases():
    fixtures = (
        ('fixed_u16_zero_minus_one', 0, 1), ('fixed_u16_mult_above_limit', 40000, 2),
        ('fixed_u16_product_exact_limit', 255, 257), ('fixed_u16_zero_identity', 65535, 0),
        ('fixed_u16_double_maximum', 65535, 65535), ('fixed_u16_underflow_and_product_wrap', 256, 257),
        ('fixed_u16_exact_difference', 1024, 24),
    )
    cases = []
    for label, a, b in fixtures:
        minus_wrap, minus_sat, minus_overflow = policies(a - b, 16, signed=False)
        mult_wrap, mult_sat, mult_overflow = policies(a * b, 16, signed=False)
        cases.append(case(label, 'unsigned_ops', ('left', 'right'), (a, b),
                          (minus_wrap, minus_sat, minus_overflow, mult_wrap, mult_sat, mult_overflow)))
    return cases


def bit_cases():
    fixtures = (
        ('fixed_i8_distinguishes_right_shift_kinds', -96, 3), ('fixed_i8_truncates_high_bits', 65, 2),
        ('fixed_i8_rotate_never_drops_sign_bit', -128, 1), ('fixed_i8_shift_zero_identity', -7, 0),
        ('fixed_i8_max_shift_count', -1, 7), ('fixed_i8_zero_bit_population', 0, 6),
        ('fixed_i8_wrapped_high_bit', 127, 7),
    )
    return [
        case(label, 'signed_bits', ('value', 'count'), (value, count), shift_oracle(value, count))
        for label, value, count in fixtures
    ]


def wide_cases():
    fixtures = (
        ('fixed_u128_crosses_signed_64', str(1 << 63), 1),
        ('fixed_u128_crosses_unsigned_64', str(1 << 64), 64),
        ('fixed_u128_high_bit_rotates_in', str(1 << 127), 1),
        ('fixed_u128_all_bits', str((1 << 128) - 1), 17),
        ('fixed_u128_zero_leading_width', '0', 127),
        ('fixed_u128_distinguishes_endian_rotation', str((1 << 112) + 0x8001), 16),
    )
    return [
        case(label, 'wide_pattern', ('decimal', 'count'), (decimal, count), wide_oracle(decimal, count))
        for label, decimal, count in fixtures
    ]


def repair_cases():
    scenarios = (
        ('fixed_mixing_same_shape_not_implicit',
         'print(to_u8(250) + to_i8(1));\n',
         'print(to_u8(250) + to_u8(1));\n', '251\n'),
        ('fixed_wrapping_rejects_distinct_widths',
         'print(wrapping_add(to_u8(250), to_u16(10)));\n',
         'print(wrapping_add(to_u8(250), to_u8(10)));\n', '4\n'),
        ('fixed_bare_machine_integer_not_a_width_value',
         'bind code: u16 = 300;\nprint(code);\n',
         'bind code: u16 = to_u16(300);\nprint(code);\n', '300\n'),
    )
    cases = []
    for label, original, repaired, stdout in scenarios:
        cases.extend((
            {'id': label + '_broken', 'source': original, 'expected': release.failure('E0015')},
            {'id': label + '_fixed', 'source': repaired, 'expected': release.success(stdout)},
        ))
    return cases


def generate():
    return [
        row('signed-add-policy', 'code_generation', 'Compare wrapping, saturation, and overflow for i8 addition',
            'Convert both representable operands to i8. Print wrapping sum, saturating sum, '
            'then the wrapped value and overflow flag returned by overflowing_add.', addition_cases(), '''
funcra signed_add(a: integer, b: integer) -> unit {
    bind x = to_i8(a);
    bind y = to_i8(b);
    bind checked = overflowing_add(x, y);
    print(wrapping_add(x, y), saturating_add(x, y), checked[0], checked[1]);
}'''),
        row('unsigned-operation-policy', 'code_generation', 'Separate unsigned underflow from multiplication overflow',
            'For u16 difference and product, print the wrapped value, saturated endpoint when '
            'needed, and overflow flag. Zero and the maximum endpoint are valid.', unsigned_cases(), '''
funcra unsigned_ops(a: integer, b: integer) -> unit {
    bind x = to_u16(a);
    bind y = to_u16(b);
    bind delta = overflowing_sub(x, y);
    bind product = overflowing_mul(x, y);
    print(wrapping_sub(x, y), saturating_sub(x, y), delta[1],
          wrapping_mul(x, y), saturating_mul(x, y), product[1]);
}'''),
        row('signed-bit-pattern', 'code_generation', 'Distinguish arithmetic and logical shifts on the same i8 bits',
            'Return truncated left shift, arithmetic right shift, logical right shift, left '
            'rotation and bit population. All operations use the eight-bit storage width.', bit_cases(), '''
funcra signed_bits(n: integer, count: integer) -> unit {
    bind x = to_i8(n);
    print(x << count, x >> count, x >>> count, bits_rotate_left(x, count), bits_count_ones(x));
}'''),
        row('wide-decimal-conversion', 'code_generation', 'Convert decimal text to u128 without an intermediate i64',
            'Parse an exact nonnegative decimal through BigInt to a u128, then print its original '
            'value, left rotation, ones count and leading zeros. Use the full 128-bit width.', wide_cases(), '''
funcra wide_pattern(text: string, count: integer) -> unit {
    bind value = to_u128(bigint(text));
    print(value, bits_rotate_left(value, count), bits_count_ones(value), bits_leading_zeros(value));
}'''),
        row('width-repairs', 'diagnostic_repair', 'Make widths explicit when initializing or combining values',
            'Repair mismatched widths, signedness, or an implicit legacy integer conversion '
            'without changing the intended result.', repair_cases()),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('fixed storage corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
