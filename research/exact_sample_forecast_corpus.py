"""Exact polynomial-sample forecasts and degree audits on released alpha.1."""

from fractions import Fraction

from combinatorics_corpus import dataset_cli
import exact_linear_system_corpus as linear
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-exact-sample-forecasts.jsonl'
MAX_BYTES = 64*1024
N = 10**50+145


def recurrence(samples, stride):
    """Forecast using the constant-third-difference discrete recurrence."""
    samples = list(samples)
    if stride < 0:
        samples.reverse()
        steps = -stride
    else:
        steps = max(0,stride-3)
        if steps == 0:
            return samples[stride]
    for _ in range(steps):
        a,b,c,d = samples[-4:]
        samples.append(4*d-6*c+4*b-a)
    return samples[-1]


def polynomial_coefficients(values):
    """Use exact Gaussian elimination on a Vandermonde matrix."""
    rows = [[Fraction(x**degree) for degree in range(4)]+[Fraction(y)]
            for x,y in enumerate(values)]
    for j in range(4):
        pivot = next(i for i in range(j,4) if rows[i][j])
        rows[j],rows[pivot] = rows[pivot],rows[j]
        diagonal = rows[j][j]
        rows[j] = [v/diagonal for v in rows[j]]
        for k in range(4):
            if k != j:
                f = rows[k][j]
                rows[k] = [v-f*z for v,z in zip(rows[k],rows[j],strict=True)]
    return [row[-1] for row in rows]


def audit(samples):
    coeff = polynomial_coefficients(samples[:4])
    degree = next((i for i in reversed(range(1,4)) if coeff[i]),0)
    observed = samples[4]
    predicted = sum(v*4**i for i,v in enumerate(coeff))
    return degree,observed==predicted,int(predicted)


FORECAST = (
    ('forecast_constant_wide',(N,N,N,N),25),
    ('forecast_signed_cubic_forward',(0,-1,-8,-27),11),
    ('forecast_signed_cubic_backward',(0,-1,-8,-27),-11),
    ('forecast_nonpolynomial_prefix_interpolant',(7,28,-3,81),-2),
    ('forecast_exact_internal_sample',(5,-1,N,9),2),
    ('forecast_large_second_difference',(N,0,-N,-2*N+127),64),
    ('forecast_zero_origin',(-9,10,8,-4),0),
    ('forecast_cancellation_large_slope',(N,2*N,3*N,4*N),-1),
)

AUDIT = (
    ('sample_audit_constant',(N,N,N,N,N)),
    ('sample_audit_linear',(N,0,-N,-2*N,-3*N)),
    ('sample_audit_quadratic',(0,1,4,9,16)),
    ('sample_audit_cubic_signed',(0,-1,-8,-27,-64)),
    ('sample_audit_corrupted_cubic',(0,-1,-8,-27,-63)),
    ('sample_audit_all_zero_then_nonzero',(0,0,0,0,N)),
    ('sample_audit_wide_quadratic',(N,2*N,5*N,10*N,17*N)),
    ('sample_audit_nonmonotonic',(6,8,-2,19,99)),
)

ARGS = 'a: bigint, b: bigint, c: bigint, d: bigint'
FORECAST_REF = f'''
pure funcra forecast({ARGS}, target: integer) -> bigint {{
    bind n = bigint_from_integer(target);
    bind one = bigint("1");
    bind two = bigint("2");
    bind c2 = n*(n-one)/two;
    bind c3 = n*(n-one)*(n-two)/bigint("6");
    bind first = b-a;
    bind second = c-b-first;
    bind third = (d-c)-(c-b)-second;
    return a+n*first+c2*second+c3*third;
}}
'''
AUDIT_REF = f'''
pure funcra inspect_samples({ARGS}, fifth: bigint) -> tuple<integer,boolean,bigint> {{
    bind zero = bigint("0");
    bind first = b-a;
    bind second = (c-b)-first;
    bind third = ((d-c)-(c-b))-second;
    bind predicted = d+(d-c)+((d-c)-(c-b))+third;
    if third != zero {{ return (3,fifth==predicted,predicted); }}
    if second != zero {{ return (2,fifth==predicted,predicted); }}
    if first != zero {{ return (1,fifth==predicted,predicted); }}
    return (0,fifth==predicted,predicted);
}}
'''


def literals(values):
    return ', '.join(f'bigint("{v}")' for v in values)


def generate():
    future = []
    for label,values,target in FORECAST:
        expected = recurrence(values,target)
        h = f'print(forecast({literals(values)}, {target}));\n'
        future.append(release.case(label,{'known':list(map(str,values)),'target':target},
                                   h,release.out(expected)))
    audits = []
    for label,values in AUDIT:
        h = f'bind result = inspect_samples({literals(values)});\nprint(result[0], result[1], result[2]);\n'
        audits.append(release.case(label,{'known':list(map(str,values[:4])),'fifth':str(values[4])},
                                   h,release.out(*audit(values))))
    result = [
        release.record('exact-sample-forecast-cubic','code_generation','Forecast signed-index cubic samples exactly',
                       'Given samples at indices 0 through 3, evaluate the degree-at-most-three interpolant '
                       'at the requested signed integer index. Preserve exact BigInt samples and output. '
                       'Negative indices extend the same sequence, not a clipped index.',
                       'advanced',[],future,FORECAST_REF),
        release.record('exact-sample-forecast-audit','code_generation','Audit whether a fifth sample matches the fitted degree',
                       'Fit the first four samples at indices 0 through 3. Return the minimal degree '
                       '(zero for constants), whether the observed fifth sample matches, and the '
                       'predicted fifth reading. Do not fit the fifth observation itself.',
                       'advanced',[],audits,AUDIT_REF),
    ]
    for row in result:
        row['provenance'] = {'kind':'original_generated','oracle':'exact_sample_forecast_corpus:v1',
                             'source_references':[linear.SOURCE]}
    return result


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(canonical)<=MAX_BYTES or actual!=canonical:
        raise ValueError('sample forecasts corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
