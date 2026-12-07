"""Scoped loop, index admission, and range invariant tasks for Scarp alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-loop-range.jsonl'
MAX_BYTES = 64 * 1024
MAX_INTEGER = 2**63 - 1
DOC = 'docs/language.md'
LOOP_EXAMPLE = 'examples/repeat.srp'
PINNED_SOURCES = {
    DOC: 'e7dba583c8a53845059b585c296da0e674e0fbb2',
    LOOP_EXAMPLE: 'd19b37f0c7454e64f7c8a093782c01c8cdc05711',
}


def grid_oracle(rows, columns, stop, modulus):
    """Count a filtered rectangular region; no loop-transfer simulation."""
    area = min(columns, stop)
    cells = [(i, j) for i in range(1, rows, 2) for j in range(area)
             if (i + j) % modulus]
    return len(range(1, rows, 2)), len(cells), sum(100 * i + j for i, j in cells)


def binary_prefix_oracle(n, goal):
    """Use binary text positions, then integer powers to recover the suffix."""
    digits = format(n, 'b')[::-1] if n else ''
    positions = [i + 1 for i, ch in enumerate(digits) if ch == '1']
    consumed = positions[goal - 1] if goal <= len(positions) else len(digits)
    return consumed, min(goal, len(positions)), n // (2**consumed)


def loop_bounds_oracle(start, decrement):
    """Arithmetic series for repeat, ceiling division for a decreasing guard."""
    return start, start * (start - 1) // 2, (start + decrement - 1) // decrement


def row(slug, category, title, description, cases, reference=None):
    record = release.record('loop-range-' + slug, category, title, description,
                            'intermediate', [], cases, reference)
    record['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'loop_range_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return record


def cases(function, parameters, fixtures, oracle):
    return [
        release.case('loop_range_' + label,
                     dict(zip(parameters, operands, strict=True)),
                     f'{function}({", ".join(map(release.text, operands))});\n',
                     release.out(*oracle(*operands)))
        for label, *operands in fixtures
    ]


def repair_cases():
    scenarios = (
        ('frozen_index', 'repeat 3 as i { i += 10; print(i); }\n',
         'repeat 3 as i { var changed = i; changed += 10; print(changed); }\n',
         'E0013', '10\n11\n12\n'),
        ('continue_at_loop_depth', 'continue;\nprint(4);\n',
         'repeat 3 as i { if i == 1 { continue; } print(i); }\nprint(4);\n',
         'E0016', '0\n2\n4\n'),
        ('zero_still_typechecked', 'repeat 0 as i { i = 12; }\nprint(7);\n',
         'repeat 0 as i { var changed = i; changed = 12; print(changed); }\nprint(7);\n',
         'E0013', '7\n'),
    )
    return [
        case
        for label, broken, repaired, code, stdout in scenarios
        for case in (
            {'id': f'loop_range_{label}_broken', 'source': broken, 'expected': release.failure(code)},
            {'id': f'loop_range_{label}_fixed', 'source': repaired, 'expected': release.success(stdout)},
        )
    ]


def generate():
    return [
        row('nested-grid', 'code_generation', 'Scan a grid using scoped repeat and while transfers',
            'Visit the odd row indices only. Advance each column before applying controls. '
            'Break only the current row at its first column at or above stop; otherwise skip '
            'cells whose row-plus-column is a multiple of the positive modulus. Print rows '
            'visited, cells selected, and the sum of 100 times each selected row plus its column.',
            cases('grid', ('rows', 'columns', 'stop', 'modulus'), (
                ('empty_rows', 0, 6, 3, 2), ('empty_columns', 7, 0, 6, 3),
                ('stop_at_zero', 7, 6, 0, 2), ('skip_only_even_row', 1, 8, 4, 1),
                ('all_residues_rejected', 9, 6, 4, 1), ('skip_first_cell', 5, 5, 3, 3),
                ('stop_equals_width', 7, 5, 5, 3), ('stop_beyond_width', 12, 7, 10, 4),
                ('exact_mix', 13, 17, 11, 6),
            ), grid_oracle), '''
funcra grid(rows: integer, columns: integer, stop: integer, modulus: integer) -> unit {
    var visited_rows = 0;
    var cells = 0;
    var score = 0;
    repeat rows as i {
        if i % 2 == 0 { continue; }
        visited_rows += 1;
        var column = 0;
        while column < columns {
            bind j = column;
            column += 1;
            if j >= stop { break; }
            if (i + j) % modulus == 0 { continue; }
            cells += 1;
            score += 100 * i + j;
        }
    }
    print(visited_rows, cells, score);
}'''),
        row('binary-prefix', 'code_generation', 'Stop consuming low bits when the requested one is reached',
            'Starting from a nonnegative signed integer, take low bits from least significant '
            'to most significant. A zero bit consumes a position but does not count towards the '
            'positive goal. Stop on the goal-th set bit or after all positions. Print positions '
            'consumed, set bits found, and the still-unconsumed high part.',
            cases('binary_prefix', ('n', 'goal'), (
                ('no_bits', 0, 1), ('one_bit', 1, 1), ('initial_zero_run', 64, 1),
                ('sparse_early_stop', 0b10100100, 1), ('sparse_middle_stop', 0b10100100, 2),
                ('goal_equals_population', 0b110101, 4), ('goal_above_population', 0b1000001, 3),
                ('maximum_first', MAX_INTEGER, 1), ('maximum_last', MAX_INTEGER, 63),
                ('high_bit_then_fallback', 2**62, 2),
            ), binary_prefix_oracle), '''
funcra binary_prefix(n: integer, goal: integer) -> unit {
    var rest = n;
    var positions = 0;
    var ones = 0;
    while rest > 0 {
        bind low = rest % 2;
        rest /= 2;
        positions += 1;
        if low == 0 { continue; }
        ones += 1;
        if ones == goal { break; }
    }
    print(positions, ones, rest);
}'''),
        row('snapshot-vs-live-bound', 'code_generation',
            'Distinguish a repeat count snapshot from a changing while guard',
            'For a nonnegative start and positive decrement, decrease the same kind of bound '
            'by decrement in each loop. The repeat count is fixed at entry; the while guard '
            'is checked against the current value. Print repeat iterations, sum of repeat '
            'indices, and while iterations. Use bounded integer inputs where all results fit.',
            cases('loop_bounds', ('start', 'decrement'), (
                ('both_empty', 0, 3), ('single', 1, 1), ('overshoot', 4, 9),
                ('exact_division', 8, 2), ('partial_last_step', 8, 3),
                ('decrement_one', 17, 1), ('larger_range', 41, 7),
                ('decrement_equals_start', 19, 19),
            ), loop_bounds_oracle), '''
funcra loop_bounds(start: integer, decrement: integer) -> unit {
    var repeat_bound = start;
    var repeat_visits = 0;
    var index_sum = 0;
    repeat repeat_bound as i {
        repeat_bound -= decrement;
        repeat_visits += 1;
        index_sum += i;
    }
    var remaining = start;
    var while_visits = 0;
    while remaining > 0 {
        remaining -= decrement;
        while_visits += 1;
    }
    print(repeat_visits, index_sum, while_visits);
}'''),
        row('control-repairs', 'diagnostic_repair', 'Repair immutable repeat indices and misplaced continue',
            'Keep repeat indices immutable and put continue inside the intended loop. '
            'A zero repeat executes no iterations but must still pass type checking.',
            repair_cases()),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('loop range corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
