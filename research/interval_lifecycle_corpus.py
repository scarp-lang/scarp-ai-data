"""Canonical half-open interval workflows over exact Scarp integer tuples."""

from collections import Counter
from itertools import pairwise

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-interval-lifecycle.jsonl'
MAX_BYTES = 64 * 1024
LOW, HIGH = -(2**63), 2**63 - 1
PINNED_SOURCES = {
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
    'docs/tuples.md': '4d1bc4041af80cc3f83e9b5e2bc2edecb5886746',
}


def union_oracle(spans):
    """Count endpoint events rather than simulating a sorted-list cursor."""
    events = Counter()
    for lo, hi in spans:
        events[lo] += 1
        events[hi] -= 1
    active = 0
    result = []
    for position, change in sorted(events.items()):
        before, active = active, active + change
        if not before and active:
            start = position
        if before and not active:
            result.append((start, position))
    return result


def intersection_oracle(left, right):
    """Pairwise intersections give an independent model of a linear scan."""
    return sorted((max(a, c), min(b, d)) for a, b in left for c, d in right
                  if max(a, c) < min(b, d))


def subtract_oracle(spans, lo, hi):
    """Partition all endpoints into elementary sections and classify coverage."""
    points = sorted({lo, hi, *(v for span in spans for v in span)})
    return union_oracle((a, b) for a, b in pairwise(points)
                        if any(c <= a < d for c, d in spans) and not lo <= a < hi)


def span_list(spans):
    return ('[list: ' + ', '.join(f'({a}, {b})' for a, b in spans) + ']'
            if spans else '[list: <tuple<integer, integer>>]')


def candidate(slug, title, contract, fixtures, reference, harness, oracle):
    cases = []
    for label, *arguments in fixtures:
        invocations = harness(*arguments)
        expected = oracle(*arguments)
        cases.append(release.case('interval_lifecycle_' + label, {
            'signature_arguments': arguments,
        }, invocations, expected))
    record = release.record('interval-lifecycle-' + slug, 'code_generation', title, contract,
                            'intermediate', [], cases, reference)
    record['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'interval_lifecycle_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return record


def generate():
    return [
        candidate('merge', 'Merge half-open ranges into maximal disjoint intervals',
                  'Given a list of half-open intervals sorted by start, with start <= end, '
                  'discard empty intervals and merge overlaps and shared endpoints. Preserve '
                  'order and use no endpoint arithmetic. Output the canonical tuple list.',
                  (
                      ('union_empty', []), ('union_empty_ranges', [(3, 3), (7, 7)]),
                      ('union_solo', [(-7, 3)]), ('union_adjacent_chain', [(0, 2), (2, 4), (4, 6)]),
                      ('union_contained', [(-5, 8), (0, 1), (7, 9)]),
                      ('union_same_start', [(2, 3), (2, 7), (2, 7), (9, 10)]),
                      ('union_empty_inside', [(0, 3), (1, 1), (5, 5), (6, 9)]),
                      ('union_signed_full', [(LOW, 0), (0, HIGH)]),
                      ('union_signed_gap', [(LOW, -1), (0, HIGH)]),
                      ('union_mixed', [(-30, -15), (-16, -10), (0, 9), (9, 12), (20, 20), (22, 23)]),
                  ), '''
pure funcra normalize(input: list<tuple<integer, integer>>) -> list<tuple<integer, integer>> {
    var out = [list: <tuple<integer, integer>>];
    var active = false;
    var left = 0;
    var right = 0;
    repeat list_len(input) as i {
        bind span = input[i];
        if span[0] == span[1] { continue; }
        if not active {
            active = true;
            left = span[0];
            right = span[1];
        } elif span[0] <= right {
            if span[1] > right { right = span[1]; }
        } else {
            out = list_push(out, (left, right));
            left = span[0];
            right = span[1];
        }
    }
    if active { out = list_push(out, (left, right)); }
    return out;
}''',
                  lambda spans: f'print(normalize({span_list(spans)}));\n',
                  lambda spans: release.out(span_list(union_oracle(spans)))),
        candidate('intersect', 'Intersect two canonical interval streams without materializing points',
                  'Given two sorted nonempty-interval lists with positive gaps between intervals '
                  'in each list, compute their half-open overlap using two indices. An empty '
                  'input is valid and touching boundaries do not overlap.',
                  (
                      ('join_empty_both', [], []), ('join_empty_left', [], [(2, 6)]),
                      ('join_touch', [(0, 2)], [(2, 4)]),
                      ('join_equal', [(0, 3), (8, 10)], [(0, 3), (8, 10)]),
                      ('join_left_contains', [(0, 10)], [(1, 3), (5, 8)]),
                      ('join_right_contains', [(1, 3), (5, 8)], [(0, 10)]),
                      ('join_crossed', [(-7, -1), (0, 4), (6, 11)], [(-2, 1), (3, 7), (10, 13)]),
                      ('join_equal_ends', [(0, 5), (7, 12)], [(3, 5), (6, 12)]),
                      ('join_signed', [(LOW, -3), (0, HIGH)], [(LOW, -4), (-2, 4), (8, HIGH)]),
                  ), '''
pure funcra overlaps(left: list<tuple<integer, integer>>, right: list<tuple<integer, integer>>)
    -> list<tuple<integer, integer>> {
    var out = [list: <tuple<integer, integer>>];
    var a = 0;
    var b = 0;
    while a < list_len(left) and b < list_len(right) {
        bind x = left[a];
        bind y = right[b];
        var lo = x[0];
        if y[0] > lo { lo = y[0]; }
        var hi = x[1];
        if y[1] < hi { hi = y[1]; }
        if lo < hi { out = list_push(out, (lo, hi)); }
        if x[1] <= y[1] { a += 1; }
        if y[1] <= x[1] { b += 1; }
    }
    return out;
}''',
                  lambda left, right: f'print(overlaps({span_list(left)}, {span_list(right)}));\n',
                  lambda left, right: release.out(span_list(intersection_oracle(left, right)))),
        candidate('subtract', 'Subtract one interval without changing an earlier list snapshot',
                  'Remove a half-open mask [lo, hi), with lo <= hi, from a canonical sorted '
                  'list of nonempty half-open ranges separated by positive gaps. Keep a '
                  'snapshot, update the current binding, then print the old and new lists. '
                  'A zero-width mask is a no-op.',
                  (
                      ('mask_empty_list', [], 0, 4), ('mask_empty_cut', [(0, 9)], 5, 5),
                      ('mask_split', [(0, 9)], 2, 6), ('mask_cover', [(0, 9)], -5, 15),
                      ('mask_touch_left', [(0, 9)], -5, 0), ('mask_touch_right', [(0, 9)], 9, 12),
                      ('mask_cross_gap', [(-5, 0), (3, 7), (10, 12)], -2, 5),
                      ('mask_erase_middle', [(0, 5), (6, 8), (10, 14)], 2, 11),
                      ('mask_signed_split', [(LOW, HIGH)], -1, 1),
                      ('mask_signed_whole', [(LOW, HIGH)], LOW, HIGH),
                  ), '''
pure funcra without(input: list<tuple<integer, integer>>, lo: integer, hi: integer)
    -> list<tuple<integer, integer>> {
    if lo == hi { return input; }
    var out = [list: <tuple<integer, integer>>];
    repeat list_len(input) as i {
        bind span = input[i];
        if span[1] <= lo or hi <= span[0] {
            out = list_push(out, span);
            continue;
        }
        if span[0] < lo { out = list_push(out, (span[0], lo)); }
        if hi < span[1] { out = list_push(out, (hi, span[1])); }
    }
    return out;
}''',
                  lambda spans, lo, hi: (f'var current = {span_list(spans)};\n'
                                          'bind saved = current;\n'
                                          f'current = without(current, {lo}, {hi});\n'
                                          'print(saved);\nprint(current);\n'),
                  lambda spans, lo, hi: (release.out(span_list(spans))
                                         + release.out(span_list(subtract_oracle(spans, lo, hi))))),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('interval lifecycle corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
