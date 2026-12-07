"""Exact 2×2 system classification and solutions using released BigInt."""

from fractions import Fraction
from math import lcm

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-exact-linear-systems.jsonl'
MAX_BYTES = 64*1024
SOURCE = {'url':release.SOURCE+'docs/bigint.md',
          'git_blob_sha':'75497c0a3f33bbf9690f31e18c6e78d636b4ec45'}
ARGS = 'a: bigint, b: bigint, c: bigint, d: bigint, u: bigint, v: bigint'


def eliminate(values):
    """Exact rational Gaussian elimination, independent of learner determinants."""
    a,b,c,d,u,v = map(Fraction, values)
    rows = [[a,b,u],[c,d,v]]
    row = 0
    for col in range(2):
        pivot = next((i for i in range(row,2) if rows[i][col]),None)
        if pivot is None:
            continue
        rows[row],rows[pivot] = rows[pivot],rows[row]
        divisor = rows[row][col]
        rows[row] = [v/divisor for v in rows[row]]
        for i in range(2):
            if i != row:
                factor = rows[i][col]
                rows[i] = [target-factor*source for target,source in zip(rows[i],rows[row],strict=True)]
        row += 1
    if any(not a and not b and u for a,b,u in rows):
        return 'inconsistent', None
    if row < 2:
        return 'family', None
    return 'unique',(rows[0][2],rows[1][2])


def rational_result(system):
    status, result = eliminate(system)
    if status != 'unique':
        return status,0,0,1
    x,y = result
    d = lcm(x.denominator,y.denominator)
    return status,x.numerator*(d//x.denominator),y.numerator*(d//y.denominator),d


def integer_result(system):
    status,x,y,d = rational_result(system)
    if status != 'unique':
        return status,0,0
    return ('integer',x,y) if d==1 else ('fractional',0,0)


N = 10**40+237
M = 10**55+193
RANK = (
    ('linear_unique_nearly_singular',(N,N-1,N+1,N,2*N-1,2*N+1)),
    ('linear_consistent_scaled_rows',(N,-2*N,3*N,-6*N,7*N,21*N)),
    ('linear_inconsistent_scaled_rows',(N,-2*N,3*N,-6*N,7*N,21*N+1)),
    ('linear_all_zero_family',(0,0,0,0,0,0)),
    ('linear_all_zero_but_nonzero_target',(0,0,0,0,0,-N)),
    ('linear_second_column_only',(0,2,0,-3,4,-6)),
    ('linear_second_constraint_zero_strict',(2,3,0,0,5,1)),
)
RATIONAL = (
    ('linear_reduces_common_factor',(2,0,0,4,2,6)),
    ('linear_opposite_pivots',(-6,0,0,8,1,-3)),
    ('linear_trailing_zero_numerator',(2,0,0,6,0,5)),
    ('linear_independent_denominators',(6,0,0,10,-1,3)),
    ('linear_row_exchange',(0,7,5,2,23,-9)),
    ('linear_very_wide_diagonal',(N,0,0,-M,1,1)),
    ('linear_rational_family_marker',(1,1,-1,-1,2,-2)),
    ('linear_rational_inconsistent_marker',(1,1,-1,-1,2,-1)),
)
INTEGER = (
    ('linear_integer_wide_numerator',(N,1,1,0,N*M+7,M)),
    ('linear_integer_both_negative',(7,-1,2,3,-10,-6)),
    ('linear_integer_zero_solution',(N,1,1,N,0,0)),
    ('linear_lattice_requires_two_integral_outputs',(1,0,0,6,7,5)),
    ('linear_lattice_negative_fractional',(3,1,0,-2,-2,1)),
    ('linear_lattice_consistent_nonunique',(2,7,4,14,1,2)),
    ('linear_lattice_inconsistent',(2,7,4,14,1,3)),
)
CLASSIFY = f'''
pure funcra classify({ARGS}) -> string {{
    bind zero = bigint("0");
    if a*d != b*c {{ return "unique"; }}
    if a==zero and b==zero and c==zero and d==zero {{
        if u==zero and v==zero {{ return "family"; }}
        return "inconsistent";
    }}
    if a*v != c*u or b*v != d*u {{ return "inconsistent"; }}
    return "family";
}}
'''
RATIONAL_SOLVER = CLASSIFY+f'''
pure funcra solve({ARGS}) -> tuple<string,bigint,bigint,bigint> {{
    bind status = classify(a,b,c,d,u,v);
    bind zero = bigint("0");
    bind one = bigint("1");
    if status != "unique" {{ return (status,zero,zero,one); }}
    var det = a*d-b*c;
    var x = u*d-b*v;
    var y = a*v-c*u;
    if det < zero {{ det = zero-det; x = zero-x; y = zero-y; }}
    bind divisor = bigint_gcd(bigint_gcd(x,y),det);
    return (status,x/divisor,y/divisor,det/divisor);
}}
'''
INTEGER_SOLVER = RATIONAL_SOLVER+f'''
pure funcra lattice({ARGS}) -> tuple<string,bigint,bigint> {{
    bind (status,x,y,denominator) = solve(a,b,c,d,u,v);
    bind zero = bigint("0");
    if status != "unique" {{ return (status,zero,zero); }}
    if denominator != bigint("1") {{ return ("fractional",zero,zero); }}
    return ("integer",x,y);
}}
'''


def row(suffix,title,prompt,examples,routine,oracle,reference):
    cases = []
    for label, values in examples:
        text_values = tuple(str(v) for v in values)
        call = routine+'('+', '.join(f'bigint("{v}")' for v in text_values)+')'
        expected = oracle(values)
        if isinstance(expected,tuple):
            harness = f'bind result = {call};\nprint('+', '.join(
                f'result[{i}]' for i in range(len(expected)))+');\n'
        else:
            expected = (expected,)
            harness = f'print({call});\n'
        cases.append(release.case(label,dict(zip('abcduv',text_values,strict=True)),
                                  harness,release.out(*expected)))
    item = release.record('exact-linear-system-'+suffix,'code_generation',title,prompt,
                          'advanced',[],cases,reference)
    item['provenance'] = {'kind':'original_generated','oracle':'exact_linear_system_corpus:v1',
                          'source_references':[SOURCE]}
    return item


def generate():
    return [
        row('rank','Distinguish unique, inconsistent and dependent exact systems',
            'For ax+by=u and cx+dy=v, return unique, inconsistent, or family. '
            'Do not narrow coefficients; all-zero coefficient rows can still be inconsistent.',
            RANK,'classify',lambda values:eliminate(values)[0],CLASSIFY),
        row('rational','Solve over rationals with one least positive common denominator',
            'Return status followed by reduced numerators for x and y and a shared positive '
            'denominator. Nonunique systems return their status and the placeholder (0,0,1).',
            RATIONAL,'solve',rational_result,RATIONAL_SOLVER),
        row('integral','Detect lattice membership without rounding a rational solution',
            'For a unique solution, return integer and both coordinates exactly if both are '
            'integral; otherwise return fractional and two zeros. Preserve the status on nonunique systems.',
            INTEGER,'lattice',integer_result,INTEGER_SOLVER),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(canonical)<=MAX_BYTES or actual!=canonical:
        raise ValueError('exact linear systems corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
