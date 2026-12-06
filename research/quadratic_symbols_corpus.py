"""Portable quadratic-symbol tasks on the published alpha.1 BigInt primitives."""
from combinatorics_corpus import dataset_cli
import release_corpus as release


DATA = release.ROOT / 'datasets' / 'v008-quadratic-symbols.jsonl'
MAX_BYTES = 64 * 1024
BIG_PRIME = (1 << 127) - 1
SMALLER_PRIME = (1 << 61) - 1
SOURCES = {
    'docs/bigint.md': '75497c0a3f33bbf9690f31e18c6e78d636b4ec45',
    'tests/bigint_number_theory.rs': 'ca3ca8ad16891f642388848007decbfa94943be7',
}


def prime_symbol(a, p):
    residue = pow(a, (p - 1) // 2, p)
    if residue not in (0, 1, p - 1):
        raise ValueError('supplied prime precondition not satisfied by oracle case')
    return -1 if residue == p - 1 else residue


PORTABLE_LEGENDRE = '''pure funcra prime_symbol(a: bigint, p: bigint) -> integer {
    bind one = bigint("1");
    bind power = bigint_pow_mod_big(a, (p-one)/bigint("2"), p);
    if power == bigint("0") { return 0; }
    if power == one { return 1; }
    return -1;
}'''


def task(name, title, contract, params, examples, oracle, reference):
    cases = []
    for label, *values in examples:
        arguments = dict(zip(params, map(str, values), strict=True))
        call = ', '.join(f'bigint("{value}")' for value in values)
        cases.append(release.case(label, arguments, f'print({name}({call}));\n',
                                  release.out(oracle(*values))))
    row = release.record(
        'quadratic-'+name.replace('_','-'), 'code_generation', title,
        contract, 'advanced', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated', 'oracle': 'quadratic_symbols_corpus:v1',
        'source_references': [{'url': release.SOURCE+path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return row


def generate():
    return [
        task('square_witness', 'Verify a signed witness for a modular square',
             'Given signed BigInts x and target and a positive modulus m, return true '
             'exactly when x² is congruent to target modulo m. This checks a supplied '
             'witness, not existence of a witness.',
             ('witness','target','modulus'),
             [('ordinary',4,1,5),('negative',-4,-4,5),('incorrect',-4,2,5),
              ('zero_divisor',6,0,12),('unit',-19,31,1),
              ('wide',BIG_PRIME+9,-BIG_PRIME+81,BIG_PRIME)],
             lambda x,a,n: pow(x,2,n) == a % n,
             '''pure funcra square_witness(x: bigint, target: bigint, m: bigint) -> boolean {
    bind square = bigint_pow_mod(x,2,m);
    bind canonical = bigint_pow_mod(target,1,m);
    return square == canonical;
}'''),
        task('prime_symbol', 'Classify a numerator by Euler’s criterion',
             'For a signed BigInt a and a supplied positive odd prime p, return 0 for '
             'multiples of p, 1 for nonzero squares modulo p and -1 otherwise. '
             'Do not attempt to test the primality precondition.',
             ('numerator','prime'),
             [('zero',0,3),('negative',-1,7),('positive',2,7),
              ('nonresidue',2,11),('large_multiple',-BIG_PRIME,BIG_PRIME),
              ('wide_prime',-7,SMALLER_PRIME),('wide_signed',-(1 << 200)+3,65537)],
             prime_symbol, PORTABLE_LEGENDRE),
        task('pair_symbol', 'Combine two supplied odd prime factors',
             'For signed BigInt a and supplied positive odd primes p and q, return '
             'the Jacobi symbol modulo p*q. Repeated primes count with multiplicity '
             'and any common factor with a gives zero. A result of +1 for composite '
             'p*q does not by itself establish a modular square.',
             ('numerator','prime_p','prime_q'),
             [('nonwitness',2,3,5),('common_to_one',9,3,5),('opposite',2,3,7),
              ('repeated',2,3,3),('repeated_zero',6,3,3),('negative',-1,7,11),
              ('wide',-((1 << 150)+9),65537,SMALLER_PRIME)],
             lambda a,p,q: prime_symbol(a,p) * prime_symbol(a,q),
             PORTABLE_LEGENDRE + '''
pure funcra pair_symbol(a: bigint, p: bigint, q: bigint) -> integer {
    return prime_symbol(a,p)*prime_symbol(a,q);
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('quadratic symbol corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
