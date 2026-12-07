"""Atomic stock transfers over released Scarp fixed-array snapshots."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-inventory-transfers.jsonl'
PINNED_SOURCES = {
    'docs/fixed-arrays.md': '215a6138c0449bfaf6e9c832b95d824c5bc8e1a6',
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
}
LOW, HIGH = -(2**63), 2**63-1
BINS = 4
MAX_BYTES = 64 * 1024


def oracle(initial, capacity, requests):
    """Plan a whole-stock candidate in Python integers, committing only if valid."""
    stock = list(initial)
    audit = []
    for source, target, amount in requests:
        if source not in range(BINS) or target not in range(BINS):
            audit.append('invalid-bin')
            continue
        if amount <= 0:
            audit.append('invalid-amount')
            continue
        if amount > stock[source]:
            audit.append('insufficient')
            continue
        if source == target:
            audit.append('unchanged')
            continue
        next_stock = [value + (amount if i == target else -amount if i == source else 0)
                      for i, value in enumerate(stock)]
        if next_stock[target] > capacity:
            audit.append('full')
            continue
        stock = next_stock
        audit.append('moved')
    return stock, audit


def request_literal(requests):
    if not requests:
        return '[list: <tuple<integer, integer, integer>>]'
    return '[list: ' + ', '.join(f'({a}, {b}, {q})' for a, b, q in requests) + ']'


def generate():
    fixtures = (
        ('no_transfers', [1, 2, 3, 4], 4, []),
        ('exact_destination_capacity', [5, 2, 0, 0], 5, [(0, 1, 3)]),
        ('one_past_capacity', [5, 2, 0, 0], 5, [(0, 1, 4)]),
        ('source_drains', [5, 0, 0, 0], 5, [(0, 3, 5)]),
        ('one_past_source', [4, 2, 1, 0], 5, [(0, 3, 5)]),
        ('reject_priority', [2, 4, 0, 1], 4, [(9, 1, 0), (0, -1, 3), (0, 1, 3), (0, 1, 1)]),
        ('empty_keeps_empty', [0, 0, 0, 0], 0, [(0, 3, 1), (0, 3, 0), (0, 0, 1)]),
        ('identity_requires_stock', [1, 0, 0, 3], 3, [(3, 3, 3), (1, 1, 1), (1, 1, -1), (0, 0, 2)]),
        ('invalid_values_after_success', [5, 1, 2, 0], 7, [(0, 1, 2), (1, 2, -2), (1, 0, 0), (1, 3, 3)]),
        ('rejection_does_not_debit', [5, 5, 0, 0], 5, [(0, 1, 5), (0, 2, 5), (1, 3, 5)]),
        ('triple_inventory_circulation', [4, 0, 0, 0], 4, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]),
        ('largest_destination_full', [HIGH, HIGH, 0, 0], HIGH, [(0, 1, 1), (1, 2, HIGH), (0, 2, HIGH)]),
        ('largest_exact_transfer', [HIGH, 0, 0, 1], HIGH, [(0, 1, HIGH), (1, 3, HIGH - 1)]),
        ('extreme_invalid_indices', [2, 0, 0, 1], 3, [(LOW, 3, 1), (0, HIGH, 1), (0, 3, LOW), (0, 3, 2)]),
        ('repeat_request_reassesses_state', [5, 0, 0, 1], 5, [(0, 3, 3), (0, 3, 3), (0, 3, 2), (3, 0, 4)]),
    )
    cases = []
    for label, initial, capacity, requests in fixtures:
        before = release.literal_collection('array', 'integer', initial)
        final, statuses = oracle(initial, capacity, requests)
        after = release.literal_collection('array', 'integer', final)
        audit = release.literal_collection('list', 'string', statuses)
        cases.append(release.case('inventory_transfers_' + label,
            {'initial': initial, 'capacity': capacity, 'requests': requests},
            f'bind original = {before};\n'
            f'bind result = transfer_batch(original, {capacity}, {request_literal(requests)});\n'
            'print(original);\nprint(result[0]);\nprint(result[1]);\n',
            release.out(before) + release.out(after) + release.out(audit)))
    row = release.record(
        'inventory-transfers-atomic-bins', 'code_generation',
        'Process atomic stock transfers with deterministic rejection precedence',
        'Four bins start between zero and a shared nonnegative capacity. Every request is '
        '(source, destination, amount). In order, reject invalid bin IDs, nonpositive amounts '
        'and insufficient source stock. A valid same-bin transfer is unchanged before testing '
        'destination room. Reject a full destination without debiting the source; otherwise '
        'commit both updates. Print the original stock, final stock and ordered status labels.',
        'intermediate', [], cases, '''
pure funcra transfer_batch(
    original: array<integer, 4>, capacity: integer,
    requests: list<tuple<integer, integer, integer>>
) -> tuple<array<integer, 4>, list<string>> {
    var stock = original;
    var audit = [list: <string>];
    repeat list_len(requests) as index {
        bind request = requests[index];
        bind source = request[0];
        bind target = request[1];
        bind amount = request[2];
        if source < 0 or source >= 4 or target < 0 or target >= 4 {
            audit = list_push(audit, "invalid-bin");
            continue;
        }
        if amount <= 0 {
            audit = list_push(audit, "invalid-amount");
            continue;
        }
        bind have = stock[source];
        if have < amount {
            audit = list_push(audit, "insufficient");
            continue;
        }
        if source == target {
            audit = list_push(audit, "unchanged");
            continue;
        }
        bind occupied = stock[target];
        if capacity - occupied < amount {
            audit = list_push(audit, "full");
            continue;
        }
        stock = array_set(array_set(stock, source, have - amount), target, occupied + amount);
        audit = list_push(audit, "moved");
    }
    return (stock, audit);
}''')
    row['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'inventory_transfers_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return [row]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as file:
        contents = file.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or contents != expected:
        raise ValueError('inventory transfer corpus is not canonical')
    return rows, release.sha(contents)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
