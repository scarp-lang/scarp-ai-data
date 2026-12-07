"""Source-level named call, default and lexical frame cases for Scarp alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-callable-scope.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/functions.md': 'f018dcadd89cf0a560afa63b5a305544dc6a0df2',
    'tests/functions.rs': '27e2d7c0660e8dac8fdd1602f74428e4c9b17500',
    'tests/function_diagnostics.rs': '241edf41f74ed7342e63ca8487570b4fbb195e13',
}


def dispatch_oracle(operands):
    """Record source-order evaluation separately from binding by formal name."""
    bound = {}
    trace = []
    for name, value in operands:
        if name in bound or name not in ('amount', 'rate', 'fee'):
            raise ValueError('invalid dispatch fixture')
        trace.append(name)
        bound[name] = value
    amount, rate = bound['amount'], bound['rate']
    return ''.join(release.out(label) for label in trace) + release.out(
        amount * rate + bound.get('fee', amount - rate))


def defaults_oracle(explicit):
    values = dict(explicit)
    start = values.get('start', 4)
    stride = values.get('stride', start + 2)
    finish = values.get('finish', start + stride * 3)
    return start, stride, finish


def frames_oracle(seed, increment, calls):
    # Closed-form sum over fresh invocation-local shadows. The caller
    # changes its own seed once per iteration, never by the callee's edit.
    sum_of_inputs = calls * seed + calls * (calls - 1) // 2
    return sum_of_inputs + calls * increment, seed + calls


def write_record(slug, category, title, contract, cases, reference=None, *, repair=False):
    row = release.record('callable-scope-' + slug, category, title, contract,
                         'intermediate', [], cases, reference)
    paths = list(SOURCES) if repair else list(SOURCES)[:2]
    row['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'callable_scope_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': SOURCES[path]}
                              for path in paths],
    }
    return row


def dispatch_cases():
    fixtures = [
        ('call_reverse_required', [('rate', 3), ('amount', 9)]),
        ('call_declared_order', [('amount', 9), ('rate', 3)]),
        ('call_fee_first', [('fee', -2), ('rate', 7), ('amount', 4)]),
        ('call_fee_last', [('rate', -6), ('amount', 8), ('fee', 0)]),
        ('call_negative_amount', [('amount', -9), ('fee', 2), ('rate', 5)]),
        ('call_zero_rate', [('rate', 0), ('amount', 37)]),
        ('call_zero_amount', [('amount', 0), ('rate', -3)]),
    ]
    cases = []
    for label, inputs in fixtures:
        arguments = ', '.join(f'{name}: exhibit("{name}", {value})' for name, value in inputs)
        cases.append(release.case(label, {'operands': inputs}, f'print(quote({arguments}));\n',
                                  dispatch_oracle(inputs)))
    return cases


def defaults_cases():
    fixtures = [
        ('defaults_all_omitted', []),
        ('defaults_only_first_overridden', [('start', -3)]),
        ('defaults_only_middle_overridden', [('stride', 1)]),
        ('defaults_only_last_overridden', [('finish', 0)]),
        ('defaults_reverse_overrides', [('finish', 20), ('start', 8)]),
        ('defaults_explicit_negative', [('stride', -9), ('start', 5), ('finish', -3)]),
        ('defaults_zero_middle', [('stride', 0), ('start', 8)]),
    ]
    rows = []
    for label, explicit in fixtures:
        labels = ', '.join(f'{name}: {value}' for name, value in explicit)
        harness = f'bind stops = plan({labels});\nprint(stops[0], stops[1], stops[2]);\n'
        rows.append(release.case(label, {'provided': explicit}, harness,
                                 release.out(*defaults_oracle(explicit))))
    return rows


def frames_cases():
    variants = [
        ('frames_two_calls', (4, 10, 2)), ('frames_no_calls', (12, 99, 0)),
        ('frames_single_call', (-3, 6, 1)), ('frames_negative_increment', (2, -5, 3)),
        ('frames_negative_seed', (-8, 2, 5)), ('frames_zero_increment', (10, 0, 4)),
        ('frames_cancellation', (-3, 0, 7)),
    ]
    result = []
    for label, (seed, increment, calls) in variants:
        harness = (
            f'bind summary = replay_frames({seed}, {increment}, {calls});\n'
            'print(summary[0], summary[1]);\n'
        )
        args = {'seed': seed, 'increment': increment, 'calls': calls}
        result.append(release.case(label, args, harness, release.out(*frames_oracle(seed, increment, calls))))
    return result


def repair_cases():
    recipes = [
        ('scope_cannot_capture_caller',
         'pure funcra adjust(n: integer) -> integer { return n + offset; }\n'
         'bind offset = 8;\nprint(adjust(19));\n',
         'pure funcra adjust(n: integer, offset: integer) -> integer { return n + offset; }\n'
         'bind offset = 8;\nprint(adjust(19, offset));\n', 'E0010', 27),
        ('scope_default_cannot_see_later_formal',
         'pure funcra sector(width: integer = cells * 2, cells: integer = 6) -> integer '
         '{ return width; }\nprint(sector());\n',
         'pure funcra sector(cells: integer = 6, width: integer = cells * 2) -> integer '
         '{ return width; }\nprint(sector());\n', 'E0010', 12),
        ('scope_duplicate_named_operand',
         'pure funcra span(first: integer, width: integer) -> integer { return first + width; }\n'
         'print(span(first: 1, first: 7));\n',
         'pure funcra span(first: integer, width: integer) -> integer { return first + width; }\n'
         'print(span(first: 1, width: 7));\n', 'E0024', 8),
        ('scope_missing_nonunit_path',
         'pure funcra credit(rate: integer) -> integer { if rate > 2 { return rate * 7; } }\n'
         'print(credit(1));\n',
         'pure funcra credit(rate: integer) -> integer { if rate > 2 { return rate * 7; } return 0; }\n'
         'print(credit(1));\n', 'E0022', 0),
    ]
    cases = []
    for label, before, after, code, wanted in recipes:
        cases.extend((
            {'id': label + '_broken', 'source': before, 'expected': release.failure(code)},
            {'id': label + '_fixed', 'source': after, 'expected': release.success(release.out(wanted))},
        ))
    return cases


def generate():
    return [
        write_record('named-evaluation-order', 'code_generation',
                     'Evaluate named arguments in source order, then bind by name',
                     'Produce the exact trace from the argument expressions in source order, '
                     'then print amount times rate plus fee. The omitted fee is amount minus rate. '
                     'Every explicit argument is evaluated exactly once.',
                     dispatch_cases(), '''
funcra exhibit(label: string, value: integer) -> integer {
    print(label);
    return value;
}
pure funcra quote(amount: integer, rate: integer, fee: integer = amount - rate) -> integer {
    return amount * rate + fee;
}'''),
        write_record('default-dependency-chain', 'code_generation',
                     'Compute dependent defaults from the arguments bound on this call',
                     'Return start, stride and finish. An omitted start becomes 4, omitted stride '
                     'becomes the chosen start plus 2, and omitted finish becomes the chosen '
                     'start plus three times the chosen stride. Explicit zero is not omitted.',
                     defaults_cases(), '''
pure funcra plan(start: integer = 4, stride: integer = start + 2,
                  finish: integer = start + stride * 3) -> tuple<integer,integer,integer> {
    return (start, stride, finish);
}'''),
        write_record('fresh-local-frames', 'code_generation',
                     'Keep a mutated local shadow separate from caller state',
                     'For each call, return the current seed plus the increment by mutating a '
                     'local parameter shadow. Sum the returned values; advance the caller seed '
                     'independently by one after each call. Return the sum and the final seed.',
                     frames_cases(), '''
pure funcra revise(seed: integer, increment: integer) -> integer {
    var seed = seed;
    seed += increment;
    return seed;
}
pure funcra replay_frames(seed: integer, increment: integer, calls: integer) -> tuple<integer,integer> {
    var current = seed;
    var total = 0;
    repeat calls as frame_index {
        total += revise(current, increment);
        current += 1;
    }
    return (total, current);
}'''),
        write_record('repair-scope-and-signature', 'diagnostic_repair',
                     'Repair inaccessible bindings and invalid function signatures',
                     'Preserve the calculation while repairing a captured entry binding, a '
                     'forward default reference, a duplicate named argument, or an uncovered '
                     'value-returning path.', repair_cases(), repair=True),
    ]


def check(path):
    rows = generate()
    generated = release.bytes_for(rows)
    with path.open('rb') as stream:
        supplied = stream.read(MAX_BYTES + 1)
    if not 0 < len(generated) <= MAX_BYTES or supplied != generated:
        raise ValueError('callable scope corpus is not the canonical generated content')
    return rows, release.sha(supplied)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
