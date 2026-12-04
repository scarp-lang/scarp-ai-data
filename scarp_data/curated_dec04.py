"""Five original pending task specifications, with independent Python oracles."""
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from itertools import pairwise
import json


def generate():
    from .curated import task, integer, integers, line
    rows = []
    sig = 'pure funcra first_index(xs: list<integer>, target: integer) -> option<integer>'
    def first_oracle(xs, target):
        return line('some', xs.index(target)) if target in xs else line('none')
    rows.append(task('first-index', 'First occurrence in an unsorted list',
        'Given up to 64 signed 64-bit integers, return Some of the first zero-based index equal to target, or None if absent. Preserve input order; do not assume sorting.', sig, sig+''' {
    var i = 0;
    while i < list_len(xs) {
        if xs[i] == target { return new option<integer>::Some(i); }
        i += 1;
    }
    return new option<integer>::None();
}''', [('empty',[[],0]),('single_hit',[[9],9]),('single_miss',[[9],8]),
        ('duplicates',[[4,2,4,1],4]),('last',[[5,1,7],7]),('negative',[[0,-2,-1],-2]),
        ('extreme',[[2**63-1,-2**63],-2**63]),('full',[[0]*63+[1],1])],
        lambda xs,t: f'bind answer = first_index({integers(xs)}, {integer(t)});\nmatch on answer {{ case None {{ print("none"); }} case Some(i) {{ print("some", i); }} }}\n',
        first_oracle, ['tests/source_list_operations.rs','tests/source_option_result.rs']))

    sig = 'pure funcra longest_rise(xs: list<integer>) -> integer'
    def rise_oracle(xs):
        # Exhaustive contiguous slices, not the linear scan in the reference.
        return line(max((j-i for i in range(len(xs)) for j in range(i+1,len(xs)+1)
                         if all(a<b for a,b in pairwise(xs[i:j]))), default=0))
    rows.append(task('longest-rise','Longest strictly increasing contiguous run',
        'Return the maximum length of a contiguous strictly increasing run in a list of at most 64 signed 64-bit integers. Equal neighbors break a run. Empty input returns zero. Compare values directly to avoid overflow; do not compute a subsequence.',sig,sig+''' {
    if list_len(xs) == 0 { return 0; }
    var best = 1;
    var current = 1;
    var i = 1;
    while i < list_len(xs) {
        if xs[i - 1] < xs[i] { current += 1; }
        else { current = 1; }
        if current > best { best = current; }
        i += 1;
    }
    return best;
}''',[('empty',[[]]),('single',[[0]]),('plateau',[[1,2,2,3,4]]),
        ('decreasing',[[5,4,3,2,1]]),('restart',[[1,3,0,2,4,6]]),
        ('extremes',[[-2**63,0,2**63-1]]),('all_equal',[[7]*64]),('full',[list(range(64))])],
        lambda xs:f'print(longest_rise({integers(xs)}));\n',rise_oracle,
        ['tests/source_list_operations.rs','examples/loops.srp']))

    sig = 'pure funcra scalar_location(text: string, needle: string) -> integer'
    rows.append(task('unicode-location','Locate an exact Unicode substring by scalar index',
        'Return the first zero-based Unicode scalar index at which needle occurs, or -1 if absent. Empty needle returns zero. Do not normalize or case-fold; offsets are not UTF-8 byte offsets. Both arguments contain at most 64 scalars.',sig,sig+''' {
    return text_find(text, needle);
}''',[('empty_both',['','']),('empty_needle',['abc','']),('missing',['abc','z']),
        ('multibyte',['aé🌍b','🌍']),('repeated',['ééxé','éx']),('case',['AbC','a']),
        ('normalization',['e\u0301','é']),('escaped',['a"\\b','"\\'])],
        lambda s,t:f'print(scalar_location({json.dumps(s,ensure_ascii=False)}, {json.dumps(t,ensure_ascii=False)}));\n',
        lambda s,t:line(s.find(t)),['docs/scalar-text.md','examples/unicode_text.srp']))

    sig = 'pure funcra big_parts(n: bigint, d: bigint) -> tuple<bigint, bigint>'
    rows.append(task('bigint-divmod','Exact nonnegative BigInt quotient and remainder',
        'For 0 <= n <= 10^40 and 1 <= d <= 10^40, return the exact pair (q,r) with n=q*d+r and 0<=r<d. Do not convert to fixed-width integers or floats.',sig,sig+''' {
    return (n / d, n % d);
}''',[('zero',[0,5]),('unit',[10**40,1]),('smaller',[7,9]),('exact',[120,12]),
        ('remainder',[19,6]),('beyond_i64',[2**63+1,3]),('large_divisor',[10**40,10**30+1]),
        ('equal',[10**40,10**40])],
        lambda n,d:f'bind answer = big_parts(bigint("{n}"), bigint("{d}"));\nprint(answer[0], answer[1]);\n',
        lambda n,d:line(*divmod(n,d)),['examples/bigint_arithmetic.srp'],'advanced'))

    sig = 'pure funcra ratio_text(n: integer, d: integer) -> string'
    def ratio_oracle(n,d):
        with localcontext() as ctx:
            ctx.prec=80
            value=(Decimal(n)/Decimal(d)).quantize(Decimal('0.01'),rounding=ROUND_HALF_EVEN)
            return line(format(abs(value) if value.is_zero() else value,'.2f'))
    rows.append(task('decimal-ratio','Round an exact decimal ratio to two places',
        'For integer numerator in [-1000000,1000000] and denominator in [1,1000000], divide exactly and round to two decimal places, ties to even. Always display two fractional digits, including zero, and suppress negative zero. Do not use binary floating point.',sig,sig+''' {
    bind value = decimal_div_rounded(decimal_from_integer(n), decimal_from_integer(d), 2, "half_even");
    return decimal_format(value, 2, "half_even");
}''',[('zero',[0,7]),('third',[1,3]),('two_thirds',[2,3]),('even_tie',[1,8]),
        ('odd_tie',[3,8]),('negative_tie',[-3,8]),('negative_zero',[-1,1000]),('large',[1000000,1])],
        lambda n,d:f'print(ratio_text({integer(n)}, {integer(d)}));\n',ratio_oracle,
        ['tests/decimal_language.rs'],'advanced'))
    return rows
