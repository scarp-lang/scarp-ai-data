"""Stable Top-P prefix, visible coordinates, and full-mass selection for alpha.1."""

from fractions import Fraction

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-nucleus-policy.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/nucleus-selection.md': 'c62bccc2c4d9f49896f7b18798e7dae558e8cc65',
    'tests/nucleus_selection.rs': '88688b18ba57e269a626fecf590af18255a41d2c',
    'examples/nucleus_selection.srp': 'af84efd3c0c40c0f45f5b12a006948e6f68d4969',
}


def prefix(probabilities, threshold):
    """Use exact dyadic masses; retain original order for equal probabilities."""
    weights = [Fraction(p) for p in probabilities]
    mass = Fraction(threshold)
    if not weights or min(weights) < 0 or sum(weights) != 1 or not 0 < mass <= 1:
        raise ValueError('fixture must be an exact unit distribution and valid Top-P threshold')
    ranking = sorted(range(len(weights)), key=lambda index: (-weights[index], index))
    if mass == 1:
        return tuple(ranking)
    total = Fraction(0)
    for step, index in enumerate(ranking, 1):
        total += weights[index]
        if total >= mass:
            return tuple(ranking[:step])
    raise AssertionError('normalized distribution never exhausted below threshold')


def vector(values):
    # These finite fixtures use small dyadic fractions and signed zero, whose
    # short decimal spellings agree with Scarp's value printer.
    return '[' + ', '.join(repr(float(value)) for value in values) + ']'


def selection_output(probabilities, threshold):
    selected = prefix(probabilities, threshold)
    index_text = '[integer: ' + ', '.join(map(str, selected)) + ']'
    return release.out(index_text) + release.out(vector(probabilities[index] for index in selected))


def source_row(slug, title, contract, cases, reference):
    row = release.record('nucleus-policy-' + slug, 'code_generation', title, contract,
                         'intermediate', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated', 'oracle': 'nucleus_policy_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': blob}
                              for path, blob in SOURCES.items()],
    }
    return row


def threshold_cases():
    fixtures = [
        ('nucleus_bound_at_first', (0.25, 0.5, 0.25), 0.5),
        ('nucleus_bound_just_above_first', (0.25, 0.5, 0.25), 0.5000000000000001),
        ('nucleus_bound_after_tied_second', (0.25, 0.5, 0.25), 0.75),
        ('nucleus_bound_just_above_second', (0.25, 0.5, 0.25), 0.7500000000000001),
        ('nucleus_bound_tiny_threshold', (0.0, 0.0, 1.0), 0.015625),
        ('nucleus_bound_unsorted_four', (0.125, 0.5, 0.125, 0.25), 0.8125),
        ('nucleus_bound_tie_at_front', (0.125, 0.375, 0.125, 0.375), 0.5),
        ('nucleus_bound_tiny_threshold_tied', (0.0, 0.5, 0.5), 0.125),
    ]
    return [
        release.case(name, {'probabilities': [repr(p) for p in values], 'threshold': repr(threshold)},
                     f'show_prefix({vector(values)}, {threshold!r});\n', selection_output(values, threshold))
        for name, values, threshold in fixtures
    ]


def zero_cases():
    fixtures = [
        ('nucleus_full_interleaved_signed_zero', (0.0, 0.5, -0.0, 0.5)),
        ('nucleus_full_reversed_zero_signs', (-0.0, 0.25, 0.75, 0.0)),
        ('nucleus_full_equal_positive_weights', (0.25, -0.0, 0.25, 0.25, 0.25, 0.0)),
        ('nucleus_full_only_one_positive', (0.0, 0.0, 1.0, -0.0)),
        ('nucleus_full_trailing_negative_zero', (0.5, 0.5, -0.0)),
        ('nucleus_full_single_element', (1.0,)),
    ]
    below_full = 0.9999999999999999
    return [
        release.case(name, {'probabilities': [repr(p) for p in values]},
                     f'show_full_contrast({vector(values)});\n',
                     selection_output(values, below_full) + selection_output(values, 1.0))
        for name, values in fixtures
    ]


def window_cases():
    fixtures = [
        ('nucleus_window_inner_tie', (9.0, 0.25, 0.5, 0.25, 7.0), 1, 3, 0.75),
        ('nucleus_window_long_prefix', (3.0, 8.0, 0.125, 0.375, 0.5, 5.0), 2, 3, 0.625),
        ('nucleus_window_full_mass', (5.0, -0.0, 0.5, 0.5, 0.0, 9.0), 1, 4, 1.0),
        ('nucleus_window_starts_at_zero', (0.75, 0.25, -3.0), 0, 2, 0.75),
        ('nucleus_window_ends_at_backing_limit', (5.0, 0.0, 1.0), 1, 2, 1.0),
        ('nucleus_window_single_element', (5.0, -5.0, 1.0, 8.0), 2, 1, 0.5),
    ]
    return [
        release.case(name, {'backing': [repr(p) for p in backing], 'start': start,
                            'length': count, 'threshold': repr(threshold)},
                     f'show_window({vector(backing)}, {start}, {count}, {threshold!r});\n',
                     selection_output(backing[start:start+count], threshold) + release.out(vector(backing)))
        for name, backing, start, count, threshold in fixtures
    ]


def uniform_cases():
    fixtures = [
        ('nucleus_uniform_four_quarter', 4, 5.0, 0.5, 0.25),
        ('nucleus_uniform_four_just_above_quarter', 4, -8.0, 2.0, 0.25000000000000006),
        ('nucleus_uniform_eight_half', 8, 15.0, 0.125, 0.5),
        ('nucleus_uniform_eight_near_full', 8, 0.0, 1.0, 0.875),
        ('nucleus_uniform_two_full', 2, -12.0, 2.0, 1.0),
        ('nucleus_uniform_one', 1, 3.0, 1.0, 0.125),
    ]
    return [
        release.case(name, {'width': n, 'equal_logit': repr(logit), 'temperature': repr(temp),
                            'threshold': repr(threshold)},
                     f'show_uniform({vector([logit] * n)}, {temp!r}, {threshold!r});\n',
                     selection_output([1.0 / n] * n, threshold))
        for name, n, logit, temp, threshold in fixtures
    ]


def generate():
    return [
        source_row('smallest-crossing-prefix', 'Select the smallest prefix that reaches the target mass',
                   'For a normalized distribution, print selected indices and their original values. '
                   'Resolve equal probabilities by original index. Crossing at exactly the threshold '
                   'stops; taking one extra candidate to exceed it is incorrect.', threshold_cases(), '''
funcra show_prefix(probabilities: vector, mass: float) -> unit {
    print(top_p(probabilities, mass));
    print(top_p_values(probabilities, mass));
}'''),
        source_row('full-mass-signed-zero', 'Keep all signed zeros only at exact full mass',
                   'Compare the closest binary64 threshold below one with exactly one. Preserve '
                   'the original signed-zero values and their relative input order at full mass.',
                   zero_cases(), '''
funcra show_full_contrast(probabilities: vector) -> unit {
    print(top_p(probabilities, 0.9999999999999999));
    print(top_p_values(probabilities, 0.9999999999999999));
    print(top_p(probabilities, 1.0));
    print(top_p_values(probabilities, 1.0));
}'''),
        source_row('window-local-coordinates', 'Select within a window without touching its backing vector',
                   'Print indices relative to the visible window, selected original window values, '
                   'and the intact backing vector. Ignore values outside the visible window.',
                   window_cases(), '''
funcra show_window(backing: vector, start: integer, count: integer, mass: float) -> unit {
    bind visible = window(backing, start, count);
    print(top_p(visible, mass));
    print(top_p_values(visible, mass));
    print(backing);
}'''),
        source_row('uniform-normalized-logits', 'Normalize equal logits before selecting a stable prefix',
                   'Apply temperature softmax to equal logits of dyadic length before Top-P. '
                   'Temperature or a common offset must not break equal weights or original-order ties.',
                   uniform_cases(), '''
funcra show_uniform(scores: vector, temperature: float, mass: float) -> unit {
    bind probabilities = softmax_temp(scores, temperature);
    print(top_p(probabilities, mass));
    print(top_p_values(probabilities, mass));
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('nucleus policy corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
