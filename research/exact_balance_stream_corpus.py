"""Exact running-balance requirements and drawdown intervals for Scarp alpha.1."""

from itertools import accumulate

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-exact-balance-streams.jsonl'
MAX_BYTES = 64*1024
SOURCE = {'url':release.SOURCE+'docs/bigint.md',
          'git_blob_sha':'75497c0a3f33bbf9690f31e18c6e78d636b4ec45'}
WIDE = 10**65+343


def history(events):
    return [0,*accumulate(map(int,events))]


def reserve(events):
    """Compute the entire reference trajectory, including the empty prefix."""
    values = history(events)
    low = min(values)
    return -low,values.index(low),values[-1],sum(value==low for value in values)


def loss_window(events):
    """Enumerate intervals to independently check a single-pass algorithm."""
    values = history(events)
    amount = max((values[i]-values[j] for i in range(len(values))
                  for j in range(i+1,len(values))),default=0)
    if amount<=0:
        return 0,0,0
    return next((amount,i,j) for i in range(len(values)) for j in range(i+1,len(values))
                if values[i]-values[j] == amount)


RESERVES = (
    ('reserve_empty',()),
    ('reserve_no_deficit',(2,6,-1)),
    ('reserve_multiple_worst_prefixes',(-5,2,-2,5,-5)),
    ('reserve_intraday_deficit_then_recovery',(20,-29,1,20)),
    ('reserve_zero_ties_include_opening',(0,1,-1,0)),
    ('reserve_exact_beyond_i64',(WIDE,-2*WIDE,-2,WIDE+1)),
    ('reserve_late_deep_loss',(WIDE-1,1,-WIDE,-WIDE-1)),
    ('reserve_signed_decimal_payload',('-0003','+0003','-0','-0002')),
)

LOSSES = (
    ('drawdown_empty',()),
    ('drawdown_only_rising',(2,4,6,8)),
    ('drawdown_peak_then_trough',(3,-1,6,-2,-10,9)),
    ('drawdown_opening_is_peak',(-WIDE,4,WIDE,-1)),
    ('drawdown_several_equal_peaks_choose_earliest',(8,0,-2,2,-9)),
    ('drawdown_several_equal_troughs_choose_earliest',(3,-5,1,-1)),
    ('drawdown_same_loss_on_disjoint_intervals',(WIDE,-WIDE,WIDE,-WIDE)),
    ('drawdown_decline_across_a_partial_recovery',(9,-5,2,-7)),
    ('drawdown_includes_one_cell',(0,0,-1,0)),
)


def prepare_scan(signature, prelude, scan, finish):
    return f'''
pure funcra {signature} {{
    var balance = bigint("0");
    var position = 0;
    {prelude}
    while position < list_len(events) {{
        balance = balance + bigint(events[position]);
        position = position + 1;
        {scan}
    }}
    {finish}
}}
'''


def row(slug,title,prompt,fixtures,solver,oracle,reference):
    cases = []
    for label,events in fixtures:
        values = tuple(map(str,events))
        source = release.literal_collection('list','string',values)
        args = {'events':values}
        expected = oracle(events)
        fields = ', '.join(f'result[{i}]' for i in range(len(expected)))
        harness = f'bind result = {solver}({source});\nprint({fields});\n'
        cases.append(release.case(label,args,harness,release.out(*expected)))
    task = release.record('exact-balance-stream-'+slug,'code_generation',title,prompt,
                          'advanced',[],cases,reference)
    task['provenance'] = {'kind':'original_generated','oracle':'exact_balance_stream_corpus:v1',
                          'source_references':[SOURCE]}
    return task


def generate():
    return [
        row('opening-reserve','Compute opening reserve from exact cumulative bounds',
            'Process signed decimal BigInt events from balance zero. Return the smallest reserve '
            'which keeps every prefix funded, the earliest index at the lowest original balance, '
            'the original ending balance, and total prefixes at that low. Prefix 0 counts.',
            RESERVES,'reserve',reserve,prepare_scan(
                'reserve(events: list<string>) -> tuple<bigint,integer,bigint,integer>',
                '''var low = balance;
    var first = 0;
    var ties = 1;''',
                '''if balance < low {
            low = balance;
            first = position;
            ties = 1;
        } else {
            if balance == low {
                ties = ties + 1;
            }
        }''',
                'return (bigint("0")-low,first,balance,ties);')),
        row('drawdown-window','Find the largest signed balance loss and earliest interval',
            'Include opening balance at prefix 0. Return the greatest fall from a preceding peak '
            'and the earliest pair of prefix indices (peak, trough), prioritizing peak then trough '
            'on equal losses. If there is no positive fall, return (0,0,0).',
            LOSSES,'window_loss',loss_window,prepare_scan(
                'window_loss(events: list<string>) -> tuple<bigint,integer,integer>',
                '''var high = balance;
    var high_at = 0;
    var loss = balance;
    var start = 0;
    var stop = 0;''',
                '''bind drop = high-balance;
        if drop > loss {
            loss = drop;
            start = high_at;
            stop = position;
        }
        if balance > high {
            high = balance;
            high_at = position;
        }''',
                'return (loss,start,stop);')),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(canonical)<=MAX_BYTES or actual!=canonical:
        raise ValueError('exact balance streams corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
