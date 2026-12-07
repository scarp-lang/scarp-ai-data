"""Exact BigInt composition and type-boundary cases for Scarp alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-bigint-composition.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/bigint.md': '75497c0a3f33bbf9690f31e18c6e78d636b4ec45',
    'tests/bigints.rs': 'ffc9f32dfa3b82a6c21b36a0300def8d46b76e6a',
    'tests/bigint_exponents.rs': '95cfb68dafd7e552008792281c58c3b63cc77737',
}
MIN_I64 = -(1 << 63)
MAX_I64 = (1 << 63) - 1


def cube(n):
    return pow(int(n), 3)


def adjacent_delta(n):
    # Finite difference identity avoids subtracting large cubes in the oracle.
    return 3 * n * (n + 1) + 1


def cubic_value(x, coeffs):
    n = int(x)
    # Evaluate each monomial independently; the reference uses Horner form.
    return sum(pow(n, power) * c for power, c in enumerate(reversed(coeffs)))


def source_row(slug, category, title, contract, cases, reference=None,
               sources=('docs/bigint.md', 'tests/bigints.rs')):
    row = release.record('bigint-composition-' + slug, category, title, contract,
                         'intermediate', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated', 'oracle': 'bigint_composition_corpus:v1',
        'source_references': [
            {'url': release.SOURCE + path, 'git_blob_sha': SOURCES[path]} for path in sources
        ],
    }
    return row


def routine_case(label, name, parameters, args, expected):
    harness = f'print({name}(' + ', '.join(map(release.text, args)) + '));\n'
    return release.case(label, dict(zip(parameters, args, strict=True)), harness, release.out(expected))


def repaired(label, original, source, expected):
    return {'id': label, 'arguments': {'original_source': original},
            'source': source, 'expected': release.success(release.out(expected))}

def static_failure_cases(repairs):
    cases = []
    for case in repairs:
        if case['id'] != 'repair_cast_after_cube':
            cases.append({
                'id': case['id'] + '_broken',
                'source': case['arguments']['original_source'] + '\n',
                'expected': release.failure('E0015'),
            })
        # The late-cast source is well-typed; only execution exposes E0007.
        cases.append(case)
    return cases



def generate():
    integers = [
        ('i64_cube_last_narrow_positive', 2097151),
        ('i64_cube_first_wide_positive', 2097152),
        ('i64_cube_exact_narrow_negative', -2097152),
        ('i64_cube_first_wide_negative', -2097153),
        ('i64_cube_minimum', MIN_I64), ('i64_cube_maximum', MAX_I64),
        ('i64_cube_zero', 0),
    ]
    strings = [
        ('text_cube_ordinary', '7208987432945296118037'),
        ('text_cube_negative', '-803702691801731986221'),
        ('text_cube_signed_zero', '-0000'), ('text_cube_padded', '+0000123'),
        ('text_cube_beyond_i64', '9223372036854775808'),
        ('text_cube_low_zero_limbs', '-1000000000000000000000000000000000000'),
        ('text_cube_limb_carry', '999999999999999999999999999999999999'),
    ]
    delta_inputs = [
        ('delta_positive_endpoint', MAX_I64), ('delta_negative_endpoint', MIN_I64),
        ('delta_left_of_zero', -1), ('delta_at_zero', 0),
        ('delta_cube_boundary', 2097152), ('delta_negative_base', -123456789),
        ('delta_positive_base', 123456789),
    ]
    polynomials = [
        ('cubic_horner_dense', ('72301961497218381112', (2, -3, 5, -7))),
        ('cubic_horner_negative_x', ('-72301961497218381112', (2, -3, 5, -7))),
        ('cubic_horner_zero_x', ('-000000', (3, -2, 1, MIN_I64))),
        ('cubic_horner_leading_zero', ('78198655434561', (0, MIN_I64, MAX_I64, 0))),
        ('cubic_horner_cancellation', ('-1', (MAX_I64, MAX_I64, MIN_I64, MIN_I64))),
        ('cubic_horner_signed_coefficients', ('+00012345', (MIN_I64, 0, MAX_I64, -1))),
        ('cubic_horner_dense_negative', ('-99999999999999999999999', (-1, -7, 3, 0))),
    ]
    return [
        source_row('widen-before-cube', 'code_generation', 'Widen an i64 before cubing',
                   'Accept any signed integer and return its exact cube as BigInt. Convert the '
                   'integer before the first multiplication; a later conversion cannot repair '
                   'integer overflow.',
                   [routine_case(label, 'cube_integer', ('n',), (n,), cube(n))
                    for label, n in integers], '''
pure funcra cube_integer(n: integer) -> bigint {
    bind x = bigint_from_integer(n);
    return x * x * x;
}'''),
        source_row('cube-decimal-input', 'code_generation', 'Cube an exact signed decimal integer string',
                   'Parse the given valid BigInt text and return its exact cube. Accept signed '
                   'text including leading zeros; never narrow to an integer or float.',
                   [routine_case(label, 'cube_text', ('n',), (n,), cube(n))
                    for label, n in strings], '''
pure funcra cube_text(n: string) -> bigint {
    return bigint_pow(bigint(n), 3);
}''', ('docs/bigint.md', 'tests/bigint_exponents.rs')),
        source_row('adjacent-cube-delta', 'code_generation', 'Subtract neighboring cubes after widening',
                   'Given any signed integer n, return (n + 1)^3 - n^3 as exact BigInt. '
                   'The increment must be exact even at the maximum signed integer.',
                   [routine_case(label, 'cube_delta', ('n',), (n,), adjacent_delta(n))
                    for label, n in delta_inputs], '''
pure funcra cube_delta(n: integer) -> bigint {
    bind a = bigint_from_integer(n);
    bind b = a + bigint_from_integer(1);
    return b * b * b - a * a * a;
}'''),
        source_row('horner-mixed-width', 'code_generation', 'Evaluate signed integer coefficients at a BigInt input',
                   'Evaluate ax^3 + bx^2 + cx + d exactly. The coefficients are signed i64 and '
                   'the input is a valid BigInt string. Use explicit widening and BigInt '
                   'intermediates, even when cancellation makes the final result small.',
                   [routine_case(label, 'horner_cubic', ('x', 'a', 'b', 'c', 'd'),
                                 (x, *coeffs), cubic_value(x, coeffs))
                    for label, (x, coeffs) in polynomials], '''
pure funcra horner_cubic(text: string, a: integer, b: integer, c: integer, d: integer) -> bigint {
    bind x = bigint(text);
    bind quadratic = bigint_from_integer(a) * x + bigint_from_integer(b);
    bind linear = quadratic * x + bigint_from_integer(c);
    return linear * x + bigint_from_integer(d);
}'''),
        source_row('repair-cube-width', 'diagnostic_repair', 'Repair four non-equivalent BigInt typing and overflow mistakes',
                   'Replace the flawed source with a program that prints the exact numeric answer. '
                   'Text belongs in bigint(...), a machine integer belongs in bigint_from_integer(...), '
                   'and a function accepting BigInt must declare BigInt inputs and output.',
                   static_failure_cases([
                       repaired('repair_cast_after_cube',
                                'bind n = 2097152; print(bigint_from_integer(n * n * n));',
                                'bind n = bigint_from_integer(2097152);\nprint(n * n * n);\n',
                                cube(2097152)),
                       repaired('repair_text_constructor_integer',
                                'bind n = bigint(27); print(n * n * n);',
                                'bind n = bigint_from_integer(27);\nprint(n * n * n);\n', cube(27)),
                       repaired('repair_machine_signature',
                                'pure funcra cube_wide(n: integer) -> integer { return n*n*n; }\n'
                                'print(cube_wide(bigint("9223372036854775808")));',
                                'pure funcra cube_wide(n: bigint) -> bigint { return n*n*n; }\n'
                                'print(cube_wide(bigint("9223372036854775808")));\n', cube(1 << 63)),
                       repaired('repair_mixed_types',
                                'bind n = bigint("10000000000000000000000"); print(n * n * 2);',
                                'bind n = bigint("10000000000000000000000");\n'
                                'print(n * n * bigint_from_integer(2));\n', 2 * 10**44),
                   ])),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('BigInt composition corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
