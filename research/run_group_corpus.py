"""Stable grouping of consecutive events with explicitly missing readings."""

from itertools import groupby

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-run-group.jsonl'
PINNED_SOURCES = {
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
    'docs/tuples.md': '4d1bc4041af80cc3f83e9b5e2bc2edecb5886746',
}
INPUT_TYPE = 'tuple<string, boolean, integer>'
OUTPUT_TYPE = 'tuple<string, integer, integer, integer>'
LOW, HIGH = -(2**63), 2**63 - 1


def summaries(events):
    """Partition by consecutive exact keys, counting unmeasured events too."""
    result = []
    for key, group in groupby(events, key=lambda event: event[0]):
        bucket = list(group)
        readings = [value for _, measured, value in bucket if measured]
        result.append((key, len(bucket), len(readings), sum(readings)))
    return result


def literal(rows, kind):
    if not rows:
        return f'[list: <{kind}>]'
    return '[list: ' + ', '.join(
        '(' + ', '.join(map(release.text, row)) + ')' for row in rows
    ) + ']'


def generate():
    specimens = (
        ('empty', []),
        ('missing_single', [('flow', False, HIGH)]),
        ('observed_zero', [('flow', True, 0)]),
        ('missing_then_present', [('flow', False, LOW), ('flow', True, -6)]),
        ('present_then_missing', [('flow', True, 2), ('flow', False, -9)]),
        ('present_duplicate', [('x', True, 12), ('x', True, 12), ('x', False, LOW)]),
        ('empty_name_is_not_a_sentinel', [('', True, 4), ('', False, 800), ('x', True, 2)]),
        ('returning_key_forms_new_group', [('a', True, 1), ('b', False, 8), ('a', True, 2)]),
        ('unicode_scalar_equality', [('é', True, 4), ('é', True, 5), ('é', False, 2)]),
        ('unicode_equal_runs', [('नमस्ते', True, 3), ('नमस्ते', True, -3), ('🌱', False, 5)]),
        ('signed_endpoints_cancel', [('x', True, HIGH), ('x', True, LOW)]),
        ('signed_minimum_with_missing_max', [('x', True, LOW), ('x', False, HIGH)]),
        ('consecutive_unmeasured_counts', [('a', False, 1), ('a', False, 2), ('b', False, 3)]),
        ('mixed_noncontiguous', [('b', True, -4), ('b', True, 3), ('a', True, 0), ('a', False, 1),
                                  ('b', True, 2), ('b', False, 0), ('', False, 7)]),
    )
    cases = [
        release.case('run_group_' + label, {'events': events},
                     f'print(summarize({literal(events, INPUT_TYPE)}));\n',
                     release.out(literal(summaries(events), OUTPUT_TYPE)))
        for label, events in specimens
    ]
    row = release.record('run-group-ordered-readings', 'code_generation',
                         'Summarize consecutive measurements without conflating missing and zero',
                         'Events are (label, measured, value). In original order, group only '
                         'consecutive equal labels. Emit (label, all events, measured events, '
                         'sum of measured values) per run. An empty label is valid; neither '
                         'missing values nor repeated readings are deduplicated. Input is '
                         'bounded and each intermediate signed sum fits an integer.',
                         'intermediate', [], cases, '''
pure funcra summarize(events: list<tuple<string, boolean, integer>>)
    -> list<tuple<string, integer, integer, integer>> {
    var out = [list: <tuple<string, integer, integer, integer>>];
    var active = false;
    var key = "";
    var total = 0;
    var measured = 0;
    var sum = 0;
    repeat list_len(events) as i {
        bind event = events[i];
        if not active or event[0] != key {
            if active { out = list_push(out, (key, total, measured, sum)); }
            active = true;
            key = event[0];
            total = 0;
            measured = 0;
            sum = 0;
        }
        total += 1;
        if event[1] {
            measured += 1;
            sum += event[2];
        }
    }
    if active { out = list_push(out, (key, total, measured, sum)); }
    return out;
}''')
    row['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'run_group_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return [row]


def check(path):
    rows = generate()
    with path.open('rb') as stream:
        actual = stream.read(64 * 1024 + 1)
    if actual != release.bytes_for(rows):
        raise ValueError('run group corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
