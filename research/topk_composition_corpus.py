"""Independent ranking-composition cases for published Scarp 0.0.8-alpha.1."""
from combinatorics_corpus import dataset_cli
import release_corpus as release


DATA = release.ROOT / 'datasets/v008-topk-composition.jsonl'
MAX_BYTES = 48 * 1024
BLOBS = {
    'docs/topk-selection.md': 'd16723e6400ceea8d12cc0bac18485a14d71d74e',
    'tests/topk_selection.rs': '0d9402692cf11292311c2329a427b37606a1f2f2',
    'docs/vectors.md': '08842f32b012dd36e1d8477210948556eea39052',
}


def rank(scores):
    """Use a full stable Python sort, independent of the implementation heap."""
    return sorted(range(len(scores)), key=scores.__getitem__, reverse=True)


def absolute_winner(scores, start, count):
    if not count:
        return -1
    return start + rank(scores[start:start + count])[0]


def unselected_at_cutoff(scores, count):
    if not count:
        return 0
    order = rank(scores)
    cutoff = scores[order[count - 1]]
    return sum(scores[i] == cutoff for i in order[count:])


def rank_inside_k(scores, candidate, count):
    order = rank(scores)[:count]
    return order.index(candidate) if candidate in order else -1


def margin(scores):
    if len(scores) < 2:
        return -1.0
    first, second, *_ = rank(scores)
    return float(scores[first] - scores[second])


def positive_in_prefix(scores, count):
    positives = sum(score > 0.0 for score in scores)
    return min(count, positives)


def vector(values):
    return '[' + ', '.join(repr(float(v)) for v in values) + ']'


def row(name, title, contract, fields, cases, oracle, implementation):
    fixtures = []
    for label, scores, *parameters in cases:
        arguments = {'scores': list(scores), **dict(zip(fields, parameters, strict=True))}
        invoke = ', '.join([vector(scores), *map(str, parameters)])
        fixtures.append(release.case(
            label, arguments, f'print({name}({invoke}));\n',
            release.out(oracle(scores, *parameters)),
        ))
    record = release.record(
        'rank-' + name.replace('_', '-'), 'code_generation', title,
        contract, 'intermediate', [], fixtures, implementation,
    )
    record['provenance'] = {
        'kind': 'original_generated', 'oracle': 'topk_composition_corpus:v1',
        'source_references': [
            {'url': release.SOURCE + path, 'git_blob_sha': sha}
            for path, sha in BLOBS.items()
        ],
    }
    return record


def generate():
    return [
        row('absolute_winner', 'Recover a winner’s absolute index from a visible window',
            'For a valid zero-based window, find the first highest score in it and return '
            'the index relative to the original vector. Return -1 for a zero-length window.',
            ('start', 'length'), [
                ('whole', (2, 5, 1), 0, 3), ('inside_tie', (99, 7, 7, 99), 1, 2),
                ('single', (4, 1, 9), 1, 1), ('terminal_empty', (4, 1), 2, 0),
                ('empty_input', (), 0, 0), ('ordered', (8, -3, -1, 100), 1, 2),
            ], absolute_winner, '''pure funcra absolute_winner(scores: vector, start: integer, count: integer) -> integer {
    if count == 0 { return -1; }
    bind local = topk(window(scores, start, count), 1);
    return start + local[0];
}'''),
        row('unselected_at_cutoff', 'Count candidates excluded by the original-index tie breaker',
            'When taking a valid top-k prefix, return how many omitted scores equal the '
            'last selected score, with signed zeros comparing equal. Return 0 for k=0.',
            ('count',), [
                ('mixed_zero', (1, -0.0, 0.0, -0.0, -1), 2),
                ('all_equal_prefix', (7, 7, 7, 7), 2),
                ('two_tie_groups', (3, 2, 3, 2, 1, 2), 3),
                ('strict_order', (1, 4, 3, 2), 3),
                ('take_all', (2, 1, 1), 3), ('take_none', (1, 1), 0),
            ], unselected_at_cutoff, '''pure funcra unselected_at_cutoff(scores: vector, count: integer) -> integer {
    if count == 0 { return 0; }
    bind sorted = topk_values(scores, count);
    bind cutoff = sorted[count-1];
    var equal_all = 0;
    var equal_kept = 0;
    repeat len(scores) as i {
        if scores[i] == cutoff { equal_all += 1; }
    }
    repeat count as i {
        if sorted[i] == cutoff { equal_kept += 1; }
    }
    return equal_all - equal_kept;
}'''),
        row('rank_inside_k', 'Report a specified candidate’s rank inside a shortlist',
            'Return the candidate’s zero-based position in the selected prefix, in highest-score '
            'then earliest-index order. If not selected or outside the input, return -1.',
            ('candidate', 'count'), [
                ('early_tie', (4, 1, 4, 2), 0, 2),
                ('late_tie', (4, 1, 4, 2), 2, 2),
                ('tied_but_omitted', (4, 1, 4, 2), 2, 1),
                ('not_present', (2, 1, 3), 4, 3), ('negative', (8, 1), -1, 1),
                ('empty', (), 0, 0),
            ], rank_inside_k, '''pure funcra rank_inside_k(scores: vector, candidate: integer, count: integer) -> integer {
    bind selected = topk(scores, count);
    repeat count as rank {
        if selected[rank] == candidate { return rank; }
    }
    return -1;
}'''),
        row('rank_margin', 'Measure the top-two score margin without rewarding a tie',
            'Return the top score minus the second-highest score. A tie makes the margin '
            'zero. Return -1.0 if fewer than two scores are present. Bounds keep subtraction finite.',
            (), [
                ('difference', (4, 1, 2)), ('equal_top', (4, 1, 4, 2)),
                ('negative_only', (-8.5, -4, -5.5)), ('zeros', (0.0, -0.0, -1)),
                ('singleton', (9,)), ('empty', ()),
            ], margin, '''pure funcra rank_margin(scores: vector) -> float {
    if len(scores) < 2 { return -1.0; }
    bind sorted = topk_values(scores, 2);
    return sorted[0] - sorted[1];
}'''),
        row('positive_in_prefix', 'Count usable positive candidates in a fixed-size shortlist',
            'Take a valid top-k prefix, then count strictly positive original scores. Both '
            'signed zeros and negative scores are unusable, even when the prefix must include them.',
            ('count',), [
                ('mixed', (-3, 0, 5, 2, -0.0), 4), ('nonpositive', (-1, -0.0, 0), 3),
                ('short_positive', (7, 8, 3, 1), 2), ('whole', (2, -1, 2, 5), 4),
                ('zero_count', (2, 3), 0), ('empty', (), 0),
            ], positive_in_prefix, '''pure funcra positive_in_prefix(scores: vector, count: integer) -> integer {
    bind selected = topk_values(scores, count);
    var usable = 0;
    repeat count as i {
        if selected[i] > 0.0 { usable += 1; }
    }
    return usable;
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as fh:
        actual = fh.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('Top-K composition corpus must match its pinned generator')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
