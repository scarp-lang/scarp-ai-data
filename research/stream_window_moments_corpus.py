"""Exact rolling-window spread and threshold detection in Scarp alpha.1."""

from fractions import Fraction
from statistics import pvariance

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-stream-window-moments.jsonl'
MAX_BYTES = 64*1024
SOURCE = {'url':release.SOURCE+'docs/bigint.md',
          'git_blob_sha':'75497c0a3f33bbf9690f31e18c6e78d636b4ec45'}
N = 10**74+137


def spreads(samples,width):
    """Compute all full windows using independent rational variance."""
    x = tuple(Fraction(int(value)) for value in samples)
    return tuple(Fraction(pvariance(x[i:i+width])) for i in range(len(x)-width+1))


def peak(samples,width):
    values = spreads(samples,width)
    if not values:
        return -1,0,1
    value = max(values)
    return values.index(value),value.numerator,value.denominator


def breach(samples,width,threshold):
    values = spreads(samples,width)
    bound = Fraction(*threshold)
    return (next((i for i,v in enumerate(values) if v>bound),-1),
            sum(v>bound for v in values),sum(v==bound for v in values))


PEAK = (
    ('spread_empty',(),3),
    ('spread_not_enough_points',(1,2,9),4),
    ('spread_one_point_is_zero',(N,1,-N),1),
    ('spread_rolling_drops_outgoing_large_value',(N,N+1,N+2,N+8,N+9,N+9),3),
    ('spread_exact_rational_half',(3,4,10,7),2),
    ('spread_equal_peaks_choose_earliest',(2,4,2,4,2),2),
    ('spread_maximum_in_last_window',(0,0,0,N),2),
    ('spread_signed_text_wide_cancellation',('-00001','+00002','-00001','+0'),3),
)

BREACH = (
    ('spread_alarm_equal_is_not_above',(1,3,1,3),2,(1,1)),
    ('spread_alarm_huge_offset_only_visible_fluctuation',(N,N+1,N+1,N+2),2,(1,8)),
    ('spread_alarm_zero_variance_width_one',(1,-5,9),1,(0,1)),
    ('spread_alarm_detects_disjoint_then_returns_below',(9,10,-3,-3,2,2,16),2,(4,1)),
    ('spread_alarm_exact_thirds',(0,0,1,0,0,2),3,(2,9)),
    ('spread_alarm_only_one_window',(1,2,3),3,(1,7)),
    ('spread_alarm_empty_and_valid_threshold',(),5,(7,10)),
    ('spread_alarm_first_breach_is_late',(0,0,0,0,1),2,(1,5)),
)


def scarp_body(parameters, output, init, each, tail):
    return f'''
pure funcra scan({parameters}) -> {output} {{
    bind zero = bigint("0");
    bind count = bigint_from_integer(width);
    bind denominator = count*count;
    var total = zero;
    var squares = zero;
    var end = 0;
    {init}
    while end < list_len(events) {{
        bind add = bigint(events[end]);
        total = total+add;
        squares = squares+add*add;
        if end >= width {{
            bind remove = bigint(events[end-width]);
            total = total-remove;
            squares = squares-remove*remove;
        }}
        end = end+1;
        if end >= width {{
            bind variance_numerator = count*squares-total*total;
            {each}
        }}
    }}
    {tail}
}}
'''


def peak_ref():
    return scarp_body('events: list<string>, width: integer', 'tuple<integer,bigint,bigint>',
        '''var first = -1;
    var largest = zero;''',
        '''if first < 0 or variance_numerator > largest {
                first = end-width;
                largest = variance_numerator;
            }''',
        '''bind gcd = bigint_gcd(largest,denominator);
    return (first,largest/gcd,denominator/gcd);''')


def breach_ref():
    return scarp_body('events: list<string>, width: integer, cap: bigint, scale: bigint', 'tuple<integer,integer,integer>',
        '''var first = -1;
    var above = 0;
    var exact = 0;
    bind limit = cap*denominator;''',
        '''bind weighted = variance_numerator*scale;
            if weighted > limit {
                if first < 0 { first = end-width; }
                above = above+1;
            }
            if weighted == limit { exact = exact+1; }''',
        'return (first,above,exact);')


def row(slug,title,prompt,fixtures,oracle,reference):
    cases = []
    for label,samples,width,*remaining in fixtures:
        events = tuple(map(str,samples))
        threshold = remaining[0] if remaining else None
        expected = oracle(samples,width,*remaining)
        args = (f'{release.literal_collection("list","string",events)}, {width}')
        arguments = {'events':events,'width':width}
        if threshold is not None:
            args += f', bigint("{threshold[0]}"), bigint("{threshold[1]}")'
            arguments['threshold'] = threshold
        harness = f'bind result = scan({args});\nprint(result[0], result[1], result[2]);\n'
        cases.append(release.case(label,arguments,harness,release.out(*expected)))
    item = release.record('stream-window-moment-'+slug,'code_generation',title,prompt,
                          'advanced',[],cases,reference)
    item['provenance'] = {'kind':'original_generated','oracle':'stream_window_moments_corpus:v1',
                          'source_references':[SOURCE]}
    return item


def generate():
    return [
        row('maximum','Find earliest maximum rolling population variance exactly',
            'Consider only full, consecutive windows of the supplied positive width. Return earliest '
            'start at maximum population variance and its reduced numerator/denominator, or (-1,0,1) '
            'if no window is complete. Read signed exact integer samples without narrowing.',
            PEAK,peak,peak_ref()),
        row('strict-alarm','Count exact ties and strict rolling-variance alarms separately',
            'Return the first full-window start with population variance strictly above the '
            'nonnegative rational ceiling, the number above, and the number exactly equal. '
            'The ceiling denominator is positive and no strict breach means first=-1.',
            BREACH,breach,breach_ref()),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(canonical)<=MAX_BYTES or actual!=canonical:
        raise ValueError('rolling-window moments corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
