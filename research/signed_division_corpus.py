"""Original exact signed-division applications for the published alpha.1."""
from fractions import Fraction
from math import ceil
from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-signed-division.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/bigint.md': '75497c0a3f33bbf9690f31e18c6e78d636b4ec45',
    'tests/bigint_divmod.rs': '45d526026a07acefc257b7df594834e7eebda26a',
}
HUGE = 10**122 + 47
WIDTH = 10**60 + 331


def centered(n, d):
    remainder = n % d
    return remainder if 2*remainder < d else remainder - d


def window(n, d, offset):
    return offset + ceil(Fraction(n-offset,d))*d


def record(name, title, statement, params, examples, expected, source, pair=False):
    rows = []
    for label, *args in examples:
        rendered = ','.join(f'bigint("{arg}")' for arg in args)
        actual = expected(*args)
        if pair:
            harness = f'bind got = {name}({rendered}); print(got[0], got[1]);\n'
            answer = release.out(*actual)
        else:
            harness = f'print({name}({rendered}));\n'
            answer = release.out(actual)
        rows.append(release.case(label, dict(zip(params,map(str,args),strict=True)), harness, answer))
    row = release.record(
        'signed-exact-'+name.replace('_','-'), 'code_generation', title,
        statement, 'advanced', [], rows, source)
    row['provenance'] = {
        'kind':'original_generated', 'oracle':'signed_division_corpus:v1',
        'source_references': [{'url':release.SOURCE+path,'git_blob_sha':sha}
                              for path,sha in SOURCES.items()],
    }
    return row


def generate():
    return [
        record('block_locator', 'Locate a signed address in a fixed-width block',
               'For a signed BigInt address n and positive width, return (block, offset) '
               'such that n = block * width + offset and 0 <= offset < width. All arguments '
               'and answers are exact BigInts, including addresses below zero.',
               ('address','width'),
               [('zero',0,7),('last_previous',-1,9),('negative_boundary',-18,9),
                ('positive_offset',19,9),('huge_negative',-HUGE,WIDTH),
                ('unit',-HUGE,1)], divmod,
               '''pure funcra block_locator(n: bigint, w: bigint) -> tuple<bigint,bigint> {
    bind qr = bigint_divmod(n,w);
    if qr[1] < bigint("0") { return (qr[0]-bigint("1"),qr[1]+w); }
    return qr;
}''', pair=True),
        record('centered_phase', 'Normalize a signed phase around zero',
               'For positive period p choose the unique signed BigInt r congruent to n modulo p '
               'with -p <= 2*r < p. The even-period half-turn resolves to the negative endpoint.',
               ('phase','period'),
               [('negative_tie',-4,8),('positive_tie',4,8),('odd_positive',4,7),
                ('odd_negative',-3,7),('multiples',-100,10),
                ('huge',HUGE,WIDTH),('unit',-HUGE,1)], centered,
               '''pure funcra centered_phase(n: bigint, p: bigint) -> bigint {
    var r = n % p;
    if r < bigint("0") { r += p; }
    if r+r >= p { return r-p; }
    return r;
}'''),
        record('next_sample', 'Find the first point on an offset sampling grid',
               'For signed BigInt bound and origin and positive step, return the smallest '
               'grid point x >= bound with x = origin + k*step for some integer k. '
               'An exact hit must be returned unchanged. Negative k is allowed.',
               ('bound','step','origin'),
               [('exact',21,7,0),('next',22,7,0),('negative_index',11,10,40),
                ('negative_bound',-42,6,1),('ahead',0,7,-1),('huge',HUGE,WIDTH,-HUGE)],
               window,
               '''pure funcra next_sample(bound: bigint, step: bigint, origin: bigint) -> bigint {
    bind qr = bigint_divmod(bound-origin,step);
    var k = qr[0];
    if qr[1] > bigint("0") { k += bigint("1"); }
    return origin + k*step;
}'''),
        record('round_even', 'Round an exact ratio to the nearest even tie',
               'Return the closest BigInt to signed numerator divided by positive denominator, '
               'breaking exact half ties toward the even integer. Never convert to float.',
               ('numerator','denominator'),
               [('even_positive_tie',5,2),('odd_positive_tie',7,2),
                ('even_negative_tie',-5,2),('odd_negative_tie',-7,2),
                ('negative_non_tie',-8,3),('exact',12,2),
                ('huge_half',2*HUGE+1,2),('huge_denominator',-HUGE,WIDTH)],
               lambda n,d: round(Fraction(n,d)),
               '''pure funcra round_even(n: bigint, d: bigint) -> bigint {
    bind qr = bigint_divmod(n,d);
    bind distance = bigint_abs(qr[1]);
    bind twice = distance+distance;
    if twice < d { return qr[0]; }
    if twice == d {
        if qr[0] % bigint("2") == bigint("0") { return qr[0]; }
    }
    if n < bigint("0") { return qr[0]-bigint("1"); }
    return qr[0]+bigint("1");
}'''),
        record('signed_cover', 'Count intersected fixed-width blocks',
               'For signed BigInt endpoints start <= end and positive width, return the number '
               'of fixed-width blocks intersecting the half-open integer interval [start,end). '
               'Block k contains integers k*width through (k+1)*width-1. Empty intervals count zero.',
               ('start','end','width'),
               [('empty',-1,-1,7),('one',-7,-6,7),('exact',1,7,7),
                ('straddle',-1,1,7),('many',-43,71,7),('huge',-HUGE,HUGE,WIDTH)],
               lambda a,b,w: 0 if a==b else (b-1)//w-a//w+1,
               '''pure funcra block_floor(n: bigint, w: bigint) -> bigint {
    bind pair = bigint_divmod(n,w);
    if pair[1] < bigint("0") { return pair[0]-bigint("1"); }
    return pair[0];
}
pure funcra signed_cover(first: bigint, stop: bigint, width: bigint) -> bigint {
    if first == stop { return bigint("0"); }
    return block_floor(stop-bigint("1"),width)-block_floor(first,width)+bigint("1");
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as file:
        content = file.read(MAX_BYTES+1)
    if not 0 < len(expected) <= MAX_BYTES or content != expected:
        raise ValueError('signed-division corpus is not the canonical generated content')
    return rows, release.sha(content)


def main():
    return dataset_cli(description=__doc__, data=DATA, generate=generate, check=check)


if __name__ == '__main__':
    raise SystemExit(main())
