"""Shortest directed hops and stable edge-order ties in released Scarp."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-route-discovery.jsonl'
PINNED_SOURCES = {
    'docs/fixed-arrays.md': '215a6138c0449bfaf6e9c832b95d824c5bc8e1a6',
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
}


def shortest(edges, origin):
    """Enumerate simple paths, minimizing (hop count, edge-order sequence)."""
    best = [None] * 6

    def visit(path, ordinals):
        vertex = path[-1]
        preference = (len(ordinals), ordinals)
        if best[vertex] is None or preference < best[vertex][0]:
            best[vertex] = (preference, path)
        for ordinal, (source, target) in enumerate(edges):
            if source == vertex and target not in path:
                visit((*path, target), (*ordinals, ordinal))

    visit((origin,), ())
    distance = [entry[0][0] if entry else -1 for entry in best]
    previous = [entry[1][-2] if entry and len(entry[1]) > 1 else -1 for entry in best]
    return distance, previous


def graph_literal(edges):
    if not edges:
        return '[list: <tuple<integer, integer>>]'
    return '[list: ' + ', '.join(f'({a}, {b})' for a, b in edges) + ']'


def generate():
    fixtures = (
        ('isolated', 0, []),
        ('self_cycle', 0, [(0, 0), (1, 1)]),
        ('direction_not_reversed', 2, [(0, 1), (1, 2)]),
        ('full_chain', 0, [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)]),
        ('cycle_and_parallel', 0, [(0, 1), (0, 1), (1, 0), (1, 2), (2, 2), (2, 3)]),
        ('diamond_earlier_two', 0, [(0, 2), (0, 1), (1, 3), (2, 3)]),
        ('diamond_earlier_one', 0, [(0, 1), (0, 2), (2, 3), (1, 3)]),
        ('shorter_wins', 5, [(5, 1), (1, 0), (5, 2), (0, 3), (2, 3)]),
        ('reachable_outside_component', 3, [(0, 1), (1, 0), (3, 4), (4, 5), (5, 3), (4, 0)]),
        ('different_layer_edge_order', 4, [(4, 0), (0, 2), (0, 1), (1, 5), (2, 5), (4, 3), (3, 1)]),
        ('several_incoming', 1, [(1, 0), (1, 2), (1, 3), (3, 4), (2, 4), (0, 4), (4, 5)]),
        ('direct_edge_beats_cycle', 0, [(0, 1), (1, 2), (2, 0), (2, 5), (0, 5)]),
    )
    cases = []
    for label, origin, edges in fixtures:
        distance, previous = shortest(edges, origin)
        values = ''.join(release.out(release.literal_collection('array', 'integer', row))
                         for row in (distance, previous))
        cases.append(release.case('route_discovery_' + label, {'origin': origin, 'edges': edges},
                                  f'routes({graph_literal(edges)}, {origin});\n', values))
    result = release.record('route-discovery-directed-queue', 'code_generation',
                            'Find shortest directed hops and stable predecessors',
                            'Follow edges from the origin in a six-vertex graph numbered 0–5. '
                            'Print shortest hop distances and predecessors as two arrays. Use -1 '
                            'for unreachable distance or undefined predecessor. For equal hop '
                            'counts prefer the lexicographically earliest input edge ordinal '
                            'sequence. Parallel, self, and disconnected edges are valid.',
                            'advanced', [], cases, '''
funcra routes(edges: list<tuple<integer, integer>>, origin: integer) -> unit {
    var distance = [array: -1, -1, -1, -1, -1, -1];
    var previous = [array: -1, -1, -1, -1, -1, -1];
    var pending = [list: origin];
    var head = 0;
    distance = array_set(distance, origin, 0);
    while head < list_len(pending) {
        bind vertex = pending[head];
        head += 1;
        repeat list_len(edges) as i {
            bind edge = edges[i];
            if edge[0] != vertex { continue; }
            bind target = edge[1];
            if distance[target] != -1 { continue; }
            distance = array_set(distance, target, distance[vertex] + 1);
            previous = array_set(previous, target, vertex);
            pending = list_push(pending, target);
        }
    }
    print(distance);
    print(previous);
}''')
    result['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'route_discovery_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return [result]


def check(path):
    rows = generate()
    with path.open("rb") as stream:
        actual = stream.read(64 * 1024 + 1)
    if actual != release.bytes_for(rows):
        raise ValueError('route discovery corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
