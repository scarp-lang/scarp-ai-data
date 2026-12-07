"""Nominal variant dispatch and structured pattern candidates for Scarp alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-variant-routing.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/development/source-variants.md': 'f87b158d5cad777814b7bb4c9b999ca3c1b6159e',
    'docs/development/source-patterns.md': '185993592dc384887e2082c441655e208f26d4cf',
    'tests/source_variants.rs': '34faab0e06f4435459584178138acbdf2493640a',
    'tests/source_patterns.rs': 'eea2d26b8d64a4a4193f0b9bfe5fbb64274478dd',
}


def stock_oracle(route, units=0, rate=0):
    if route == 'Receipt':
        return 'in', units * rate
    if route == 'Shipment':
        return 'out', -units
    if route == 'Audit':
        return 'check', 0
    raise ValueError('unknown stock route')


def probe_oracle(kind, readings=(0, 0, 0), offset=0):
    if kind == 'NoData':
        return False, 0
    if kind != 'Measured' or len(readings) != 3:
        raise ValueError('expected a three-reading measurement or NoData')
    return True, readings[-1] - readings[0] + offset


def incident_oracle(kind, code=0):
    if kind == 'Escalate':
        return code
    if kind in {'RecordOnly', 'Closed'}:
        return -1
    raise ValueError('unknown incident tag')


def exact_case(label, arguments, call, expected):
    if isinstance(expected, tuple):
        columns = ', '.join(f'result[{i}]' for i in range(len(expected)))
        harness = f'bind result = {call};\nprint({columns});\n'
        output = release.out(*expected)
    else:
        harness = f'print({call});\n'
        output = release.out(expected)
    return release.case(label, arguments, harness, output)


def row(slug, category, title, contract, cases, reference=None, *, patterns=False):
    result = release.record('variant-routing-' + slug, category, title, contract,
                            'intermediate', [], cases, reference)
    paths = ['docs/development/source-variants.md', 'tests/source_variants.rs']
    if patterns:
        paths.extend(('docs/development/source-patterns.md', 'tests/source_patterns.rs'))
    result['provenance'] = {
        'kind': 'original_generated', 'oracle': 'variant_routing_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': SOURCES[path]}
                              for path in paths],
    }
    return result


def stock_cases():
    cases = []
    receipts = [('receiving_scaled', 6, 4, 'aisle'), ('receiving_zero', 0, 99, 'unused'),
                ('receiving_signed_correction', -13, 7, 'return'),
                ('receiving_negative_rate', 5, -8, 'credit')]
    for label, units, rate, note in receipts:
        args = {'tag': 'Receipt', 'units': units, 'rate': rate, 'note': note}
        payload = f'new ReceiptData {{ note: {release.text(note)}, movement: ({units}, {rate}) }}'
        case = exact_case(label, args, f'stock(new Movement::Receipt({payload}))',
                          stock_oracle('Receipt', units, rate))
        cases.append(case)
    for label, units in [('shipment_positive', 17), ('shipment_zero', 0), ('shipment_signed', -4)]:
        cases.append(exact_case(label, {'tag': 'Shipment', 'units': units},
                               f'stock(new Movement::Shipment({units}))',
                               stock_oracle('Shipment', units)))
    cases.append(exact_case('stock_audit', {'tag': 'Audit'}, 'stock(new Movement::Audit())',
                           stock_oracle('Audit')))
    return cases


def probe_cases():
    cases = []
    readings = [
        ('probe_positive', (3, 800, 12), 2), ('probe_negative', (9, 800, -3), 1),
        ('probe_zero', (5, 999, 5), 0), ('probe_discard_middle', (5, -1234, 5), 0),
        ('probe_offset', (-8, 0, -12), 15), ('probe_negative_offset', (0, 80, 3), -11),
    ]
    for label, samples, offset in readings:
        literal = release.literal_collection('array', 'integer', samples)
        call = f'probe(new Sample::Measured(({literal}, {offset})))'
        args = {'tag': 'Measured', 'readings': list(samples), 'offset': offset}
        cases.append(exact_case(label, args, call, probe_oracle('Measured', samples, offset)))
    cases.append(exact_case('probe_empty', {'tag': 'NoData'}, 'probe(new Sample::NoData())',
                            probe_oracle('NoData')))
    return cases


def incident_cases():
    cases = []
    for label, kind, amount in (
        ('escalation_positive', 'Escalate', 42), ('escalation_sentinel_payload', 'Escalate', -1),
        ('escalation_zero', 'Escalate', 0), ('escalation_negative', 'Escalate', -42),
        ('audit_payload_ignored', 'RecordOnly', 42), ('audit_zero_ignored', 'RecordOnly', 0),
        ('closed_without_payload', 'Closed', 0),
    ):
        args = {'tag': kind}
        operand = f'new Incident::{kind}'
        if kind != 'Closed':
            args['code'] = amount
            operand += f'({amount})'
        else:
            operand += '()'
        cases.append(exact_case(label, args, f'incident_score({operand})', incident_oracle(kind, amount)))
    return cases


def repair_cases():
    header = (
        'variant Selection { Cancelled, Saved(integer), Deferred }\n'
        'bind action = new Selection::Deferred();\n'
    )
    actions = [
        ('match_missing_deferred', 'case Cancelled {} case Saved(_) {}',
         'case Cancelled {} case Saved(_) {} case Deferred { print("queued"); }', 'queued', 'E0076'),
        ('match_early_wildcard', 'case _ { print("other"); } case Deferred {}',
         'case Deferred { print("queued"); } case _ { print("other"); }', 'queued', 'E0076'),
        ('match_duplicate_saved', 'case Saved(_) {} case Saved(value) {} case _ {}',
         'case Saved(_) {} case _ { print("no saved value"); }', 'no saved value', 'E0076'),
        ('match_payload_on_empty_case', 'case Deferred(value) {} case _ {}',
         'case Deferred { print("no payload"); } case _ {}', 'no payload', 'E0075'),
    ]
    cases = []
    for name, broken, fixed, stdout, code in actions:
        cases.extend([
            {'id': name + '_broken', 'source': header + 'match on action { ' + broken + ' }\n',
             'expected': release.failure(code)},
            {'id': name + '_fixed', 'source': header + 'match on action { ' + fixed + ' }\n',
             'expected': release.success(release.out(stdout))},
        ])
    return cases


def generate():
    return [
        row('stock-movement', 'code_generation', 'Route stock actions using kind and structured payload',
            'Return a label and quantity change. A receipt uses signed units times rate from a '
            'nested record/tuple payload; ignore the note. A shipment negates its signed units. '
            'An audit has no payload and returns zero.', stock_cases(), '''
record ReceiptData { note: string, movement: tuple<integer,integer> }
variant Movement { Receipt(record ReceiptData), Shipment(integer), Audit }
pure funcra stock(value: variant Movement) -> tuple<string,integer> {
    match on value {
        case Receipt({movement: (units, rate)}) { return ("in", units * rate); }
        case Shipment(units) { return ("out", -units); }
        case Audit { return ("check", 0); }
    }
}''', patterns=True),
        row('probe-samples', 'code_generation', 'Keep a measured zero separate from no data',
            'For a measurement, return true and the last minus the first reading plus its offset. '
            'Ignore the middle reading. For no data, return false and zero.', probe_cases(), '''
variant Sample { Measured(tuple<array<integer,3>,integer>), NoData }
pure funcra probe(value: variant Sample) -> tuple<boolean,integer> {
    match on value {
        case Measured(([first, _, last], offset)) { return (true, last - first + offset); }
        case NoData { return (false, 0); }
    }
}''', patterns=True),
        row('incident-wildcard', 'code_generation', 'Use a final wildcard for every non-escalation tag',
            'Return an escalation score only for Escalate, including zero, -1, and negatives. '
            'For every other tag return -1 even if it carries an identical numeric payload.',
            incident_cases(), '''
variant Incident { Escalate(integer), RecordOnly(integer), Closed }
pure funcra incident_score(value: variant Incident) -> integer {
    match on value {
        case Escalate(code) { return code; }
        case _ { return -1; }
    }
}'''),
        row('match-repairs', 'diagnostic_repair', 'Repair variant match coverage and payload mistakes',
            'Cover each tag once or place a reachable wildcard last. Use a payload pattern only '
            'on a tag that declares a payload. Preserve the intended branch output.', repair_cases()),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('variant routing corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
