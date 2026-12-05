"""Exact arithmetic, word operations, and tensor tasks for the published alpha.1."""
from fractions import Fraction
from math import comb

ARITHMETIC = 'examples/arithmetic.srp'
BIGINT = 'examples/bigint_arithmetic.srp'
BITS = 'examples/bit_fields.srp'
TENSOR = 'tests/source_tensors.rs'
SOURCE_BLOBS = {
    ARITHMETIC: '573e2780bf7f41219a559807c92ec3d250659735',
    BIGINT: 'e9918d24a5e52293f579246fdae751398047c471',
    BITS: '80b08f3d4bc61927c75a8c49816748207f8ac951',
    TENSOR: 'e5a559922c1c155f60cf72dbb87ae1fce24ec073',
}


def generate(record, case, out):
    def numeric_cases(names, vectors, harness, oracle):
        return [
            case(label, dict(zip(names, map(str, args), strict=True)),
                 harness(*args), oracle(*args))
            for label, *args in vectors
        ]

    rows = [record(
        'euclidean-phase', 'code_generation', 'Wrap a signed index into a periodic phase',
        'Return the unique r with 0 <= r < period and index-r divisible by period. '
        'The index can be any signed 64-bit integer; period is in [1, 2^63-1]. '
        'Use truncating remainder and correct negative results, without adding period to nonnegative remainders.',
        'intermediate', [ARITHMETIC], numeric_cases(
            ('index', 'period'),
            [('ordinary', 17, 5), ('negative', -17, 5), ('multiple', -50, 5),
             ('unit', -2**63, 1), ('minimum', -2**63, 2**63-1),
             ('no_overflow', 2**63-2, 2**63-1), ('zero', 0, 37)],
            lambda n, p: f'print(phase({n}, {p}));\n', lambda n, p: out(n % p)),
        '''pure funcra phase(index: integer, period: integer) -> integer {
    bind rem = index % period;
    if rem < 0 { return rem + period; }
    return rem;
}''')]
    def ordered(a, b, c, d):
        x, y = Fraction(a, b), Fraction(c, d)
        return out((x > y) - (x < y))

    rows.append(record(
        'exact-fraction-order', 'code_generation', 'Compare two ratios without overflow or rounding',
        'With signed 64-bit numerators and strictly positive signed 64-bit denominators, '
        'return -1, 0 or 1 according as a/b is below, equal to or above c/d. '
        'Use exact cross products; they need not fit a signed 64-bit integer.',
        'advanced', [ARITHMETIC, BIGINT], numeric_cases(
            ('a', 'b', 'c', 'd'),
            [('ordinary', 2, 5, 3, 7), ('equivalent', -3, 9, -1, 3),
             ('negative', -2, 3, -4, 5), ('zero', 0, 17, 0, 7),
             ('opposite_sign', 1, 2**63-1, -1, 2**63-1),
             ('below_float_resolution', 2**63-2, 2**63-1, 2**63-3, 2**63-2),
             ('minimum', -2**63, 2**63-1, -2**63+1, 2**63-1)],
            lambda a, b, c, d: f'print(fraction_order({a}, {b}, {c}, {d}));\n', ordered),
        '''pure funcra fraction_order(a: integer, b: integer, c: integer, d: integer) -> integer {
    bind left = bigint_from_integer(a) * bigint_from_integer(d);
    bind right = bigint_from_integer(c) * bigint_from_integer(b);
    if left < right { return -1; }
    if right < left { return 1; }
    return 0;
}'''))

    rows.append(record(
        'bigint-binomial', 'code_generation', 'Compute an exact binomial coefficient',
        'For 0 <= k <= n <= 200, return the exact binomial coefficient C(n,k) as BigInt. '
        'Use the multiplicative recurrence; do not use binary floating point or divide before multiplying.',
        'advanced', [BIGINT], numeric_cases(
            ('n', 'k'), [('empty', 0, 0), ('zero', 200, 0), ('diagonal', 200, 200),
                         ('ordinary', 8, 3), ('symmetric', 8, 5), ('beyond_i64', 67, 33),
                         ('largest_center', 200, 100)],
            lambda n, k: f'print(binomial({n}, {k}));\n', lambda n, k: out(comb(n, k))),
        '''pure funcra binomial(n: integer, k: integer) -> bigint {
    var count = k;
    if n - k < count { count = n - k; }
    var value = bigint_from_integer(1);
    var step = 1;
    while step <= count {
        value = value * bigint_from_integer(n - step + 1) / bigint_from_integer(step);
        step += 1;
    }
    return value;
}'''))

    def replace_word(word, offset, field):
        bits = f'{word % 2**64:064b}'
        end = 64 - offset
        replaced = bits[:end-4] + f'{field:04b}' + bits[end:]
        value = int(replaced, 2)
        return out(value if replaced[0] == '0' else value - 2**64)

    rows.append(record(
        'signed-word-nibble-replace', 'code_generation', 'Replace one nibble in a signed 64-bit word',
        'Set the four bits starting at offset (0,4,...,60) to field (0..15); preserve all other bits. '
        'Treat words as 64-bit two\'s-complement bit patterns; display the result as a signed integer.',
        'advanced', [BITS], numeric_cases(
            ('word', 'offset', 'field'),
            [('set_sign', 0, 60, 8), ('clear_sign', -2**63, 60, 0), ('clear_middle', -1, 28, 0),
             ('low', 0xA9, 0, 2), ('preserve_sign', -2**63, 4, 3),
             ('same', 0xDEAD, 8, 14), ('overwrite', 2**63-1, 60, 15)],
            lambda w, o, f: f'print(replace_nibble({w}, {o}, {f}));\n', replace_word),
        '''pure funcra replace_nibble(word: integer, offset: integer, field: integer) -> integer {
    bind mask = 15 << offset;
    return (word & ~mask) | (field << offset);
}'''))

    def gram_harness(*v):
        matrix = '[[' + ', '.join(repr(float(x)) for x in v[:3]) + '], [' + ', '.join(
            repr(float(x)) for x in v[3:]) + ']]'
        return (f'bind x: tensor<float, 2, 3> = {matrix};\n'
                'bind g = gram(x);\nprint(g[0][0], g[0][1], g[1][0], g[1][1]);\n')

    def gram_oracle(*v):
        a, b = tuple(map(Fraction, v[:3])), tuple(map(Fraction, v[3:]))
        return out(*(float(sum(i*j for i, j in zip(x, y, strict=True)))
                     for x, y in ((a, a), (a, b), (b, a), (b, b))))

    rows.append(record(
        'tensor-row-gram', 'code_generation', 'Build the Gram matrix of two tensor rows',
        'For a 2x3 float tensor X, return the 2x2 row Gram matrix X Xᵀ. '
        'The diagonal holds squared row lengths; off-diagonal entries are symmetric dot products. '
        'Do not center or normalize the data. The cases use exactly representable binary fractions.',
        'advanced', [TENSOR], numeric_cases(
            ('x00','x01','x02','x10','x11','x12'),
            [('orthogonal', 1, 0, 0, 0, 2, 0), ('identical', 1, 2, 3, 1, 2, 3),
             ('zero', 0, 0, 0, 1, 2, 3), ('opposite', 1, -2, 3, -1, 2, -3),
             ('fractional', .25, .5, 1.5, -.5, 2, 1), ('third_feature', 0, 0, 2, 0, 0, -3),
             ('cancelling', 1, 1, 1, 1, -2, 1)],
            gram_harness, gram_oracle),
        '''pure funcra gram(x: tensor<float, 2, 3>) -> tensor<float, 2, 2> {
    return matmul(x, tensor_transpose(x));
}'''))
    return rows
