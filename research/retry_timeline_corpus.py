"""Exact, synthetic retry timelines with bounded arithmetic and deadlines."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-retry-timeline.jsonl'
PINNED_SOURCES = {
    'docs/language.md': 'e7dba583c8a53845059b585c296da0e674e0fbb2',
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
}
HIGH = 2**63 - 1
MAX_BYTES = 64 * 1024


def oracle(outcomes, start_delay, cap, deadline, limit):
    """Use a closed sum of arbitrary-precision capped geometric terms."""
    times = []
    for index, outcome in enumerate(outcomes[:limit]):
        tick = sum(min(cap, start_delay * 2**i) for i in range(index))
        if tick > deadline:
            return times, 'deadline'
        times.append(tick)
        if outcome == 0:
            return times, 'success'
        if outcome == 2:
            return times, 'permanent'
    return times, 'attempt-limit' if len(times) == limit else 'input-ended'


def generate():
    fixtures = (
        ('zero_attempt_limit', [0], 2, 10, 0, 0),
        ('no_outcomes', [], 2, 10, 0, 3),
        ('initial_success_at_zero', [0, 2], 2, 10, 0, 3),
        ('initial_permanent_ignores_later_success', [2, 0], 0, 0, 0, 3),
        ('inclusive_deadline', [1, 1, 0, 2], 1, 9, 3, 4),
        ('one_tick_too_late', [1, 1, 0], 1, 9, 2, 4),
        ('capped_geometric', [1, 1, 1, 1, 0], 2, 5, 16, 6),
        ('zero_delay_all_immediate', [1, 1, 1, 0], 0, 20, 0, 9),
        ('cap_equal_initial', [1, 1, 2], 5, 5, 10, 4),
        ('tape_ends_before_limit', [1, 1], 1, 4, 9, 3),
        ('limit_wins_with_no_more_input', [1, 1], 1, 4, 9, 2),
        ('limit_beats_hypothetical_deadline', [1, 0], 1, 4, 0, 1),
        ('terminal_on_last_slot', [1, 0, 2], 5, 9, 5, 2),
        ('max_deadline_no_add_overflow', [1, 1, 0], HIGH, HIGH, HIGH, 3),
        ('max_cap_without_doubling_overflow', [1, 1, 0], HIGH // 2 + 1, HIGH, HIGH, 3),
        ('half_max_deadline_plus_cap', [1, 1, 0], HIGH // 3, HIGH, HIGH, 4),
    )
    cases = []
    for label, outcomes, start_delay, cap, deadline, limit in fixtures:
        times, stop = oracle(outcomes, start_delay, cap, deadline, limit)
        literal = release.literal_collection('list', 'integer', outcomes)
        times_text = release.literal_collection('list', 'integer', times)
        cases.append(release.case('retry_timeline_' + label,
                  {'outcomes': outcomes, 'delay': start_delay, 'cap': cap, 'deadline': deadline, 'limit': limit},
                  f'bind result = timeline({literal}, {start_delay}, {cap}, {deadline}, {limit});\n'
                  'print(result[0]);\nprint(result[1]);\n', release.out(times_text) + release.out(stop)))
    result = release.record(
        'retry-timeline-bounded-backoff', 'code_generation',
        'Schedule an exact bounded retry timeline without overflow',
        'Input is a finite tape of outcomes: 0 succeeds, 1 is transient, 2 is permanent. '
        'The first attempt is at tick 0, further gaps double from the initial delay up to '
        'cap. All timing inputs and the attempt limit are nonnegative, initial delay <= cap. '
        'Admit attempts at or before the deadline. Stop immediately for success or permanent; '
        'otherwise use attempt-limit before input-ended, and deadline only if an available '
        'next attempt would be too late. Print attempted ticks and stop reason.',
        'intermediate', [], cases, '''
pure funcra timeline(outcomes: list<integer>, initial: integer, cap: integer,
                     deadline: integer, limit: integer) -> tuple<list<integer>, string> {
    var ticks = [list: <integer>];
    var at = 0;
    var delay = initial;
    var i = 0;
    while i < limit and i < list_len(outcomes) {
        ticks = list_push(ticks, at);
        bind outcome = outcomes[i];
        if outcome == 0 { return (ticks, "success"); }
        if outcome == 2 { return (ticks, "permanent"); }
        i += 1;
        if i == limit { return (ticks, "attempt-limit"); }
        if i == list_len(outcomes) { return (ticks, "input-ended"); }
        if delay > deadline - at { return (ticks, "deadline"); }
        at += delay;
        if delay > cap - delay { delay = cap; } else { delay *= 2; }
    }
    if i == limit { return (ticks, "attempt-limit"); }
    return (ticks, "input-ended");
}''')
    result['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'retry_timeline_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return [result]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('retry timeline corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
