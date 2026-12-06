"""Version-pinned modular recurrence and period tasks for Scarp alpha.1."""
from combinatorics_corpus import dataset_cli
import release_corpus as release


DATA = release.ROOT / 'datasets/v008-modular-fibonacci.jsonl'
MAX_BYTES = 64*1024
SOURCES = {
    'docs/bigint.md':'75497c0a3f33bbf9690f31e18c6e78d636b4ec45',
    'tests/bigint_sequences_extended.rs':'3c94fdd215e295fa71c1b004645539bf1d9c278b',
    'src/bigint/sequences.rs':'777d169fc21f5d6bba1dcdd001041dc6af3eccef',
}
MAX_I64 = (1<<63)-1


def multiply(x,y,m):
    return tuple(sum(x[2*i+k]*y[2*k+j] for k in range(2))%m
                 for i in range(2) for j in range(2))


def matrix_result(n,m):
    """Independent oracle: exponentiate the transition matrix, not fast doubling."""
    if n<0 or m<1:
        raise ValueError("nonnegative index and positive modulus required")
    result,base = (1%m,0,0,1%m),(1,1,1,0)
    while n:
        if n&1:
            result = multiply(result,base,m)
        base = multiply(base,base,m)
        n >>= 1
    return result


def residue(n,m):
    return matrix_result(n,m)[1]


def period(m):
    if not 1<=m<=32:
        raise ValueError("bounded teaching oracle requires modulus in 1..32")
    identity = (1%m,0,0,1%m)
    # Look for the first matrix power returning to identity. The Scarp task
    # instead searches states by updating just one ordered Fibonacci pair.
    matrix = identity
    companion = (1,1,1,0)
    for value in range(1,m*m+1):
        matrix = multiply(matrix,companion,m)
        if matrix==identity:
            return value
    raise AssertionError('invertible recurrence must revisit its initial pair')


RECURRENCE = '''pure funcra iterate_mod(n: integer, m: integer) -> integer {
    var a = 0;
    var b = 1 % m;
    repeat n as step {
        bind next = (a+b) % m;
        a = b;
        b = next;
    }
    return a;
}'''

PERIOD = '''pure funcra pisano_period(m: integer) -> integer {
    bind start = 1 % m;
    var a = 0;
    var b = start;
    repeat m*m as step {
        bind next = (a+b) % m;
        a = b;
        b = next;
        if a == 0 and b == start { return step+1; }
    }
    return 0;
}'''

PERIODIC = '''pure funcra huge_index_residue(n: integer, m: integer) -> integer {
    return iterate_mod(n % pisano_period(m),m);
}'''

CASSINI = '''pure funcra cassini_residue(n: integer, m: bigint) -> bigint {
    bind before = bigint_fibonacci(n-1) % m;
    bind now = bigint_fibonacci(n) % m;
    bind after = bigint_fibonacci(n+1) % m;
    bind residue = (before*after - now*now) % m;
    if residue < bigint_from_integer(0) { return residue+m; }
    return residue;
}'''


def task(name,title,contract,reference,examples,oracle,*,big_mod=False):
    rows = []
    for label,values in examples:
        mod = values[-1]
        prefix = values[:-1]
        args = [str(value) for value in prefix]
        args.append(f'bigint("{mod}")' if big_mod else str(mod))
        source = f'print({name}({",".join(args)}));\n'
        rows.append(release.case(label,{'args':prefix,'modulus':str(mod)},source,
                                 release.out(oracle(*values))))
    row = release.record('fib-'+name.replace('_','-'),'code_generation',title,contract,
                         'advanced',[],rows,reference)
    row['provenance'] = {
        'kind':'original_generated','oracle':'modular_fibonacci_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha}
                            for path,sha in SOURCES.items()],
    }
    return row


def generate():
    return [
        task('iterate_mod','Compute a short Fibonacci recurrence modulo m',
             'For 0 <= n <= 2048 and 1 <= m <= 10^9, compute F(n) reduced to [0,m). '
             'Reduce at each step, never compute F(n) in a machine integer.',
             RECURRENCE,[
                 ('zero_index',(0,23)),('first',(1,23)),('one_modulus',(33,1)),
                 ('crosses_i64',(95,1_000_000_000)),('composite',(257,1000)),
                 ('bound',(2048,999_999_937)),
             ],residue),
        task('pisano_period','Find the first recurrence pair reset',
             'For 1 <= m <= 32, find the smallest positive t for which the '
             'ordered pair (F(t),F(t+1)) is (0,1 mod m) modulo m. Search at most m² steps. '
             'Returning to any F(t)=0 is not enough. For m=1 the period is one.',
             PERIOD,[
                 ('single_state',(1,)),('binary',(2,)),('odd_prime',(7,)),
                 ('power_two',(32,)),('prime_square',(25,)),('mixed_composite',(30,)),
             ],period),
        task('huge_index_residue','Reduce a huge index using a proved period',
             'For 0 <= n <= the signed integer maximum and 1 <= m <= 32, compute '
             'the residue by reducing n modulo the first ordered pair period, then '
             'running only the remaining short recurrence.',
             '\n\n'.join((RECURRENCE,PERIOD,PERIODIC)),[
                 ('maximum_binary',(MAX_I64,2)),('maximum_prime',(MAX_I64,17)),
                 ('power_bit',(1<<62,32)),('exact_multiple',(10**18,5)),
                 ('near_period_edge',(10**18-1,5)),('huge_trivial',(MAX_I64,1)),
             ],residue),
        task('cassini_residue','Normalize the signed Cassini difference',
             'For 1 <= n <= 1000 and positive BigInt m, evaluate '
             'F(n−1)F(n+1)−F(n)² modulo m with canonical nonnegative output. '
             'Work on the three Fibonacci residues and correct a negative truncating remainder.',
             CASSINI,[
                 ('odd_one',(1,7)),('even_two',(2,7)),('trivial_cassini',(201,1)),
                 ('wide_even',(500,2**127-1)),('wide_odd',(501,10**40+17)),
                 ('negative_wrap',(999,2**64)),
             ],lambda n,m:(1 if n%2==0 else -1)%m,big_mod=True),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(expected)<=MAX_BYTES or actual!=expected:
        raise ValueError('modular Fibonacci corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__=='__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
