"""Independent spanning-subset and min-plus matrix oracles."""
from itertools import combinations, product

from check_individual_lookup import integer, require

FOREST = "exact-minimum-spanning-forest"
HOP = "minimum-exact-hop-walk"
TASKS = {FOREST: 14, HOP: 14}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1
MAX_VERTICES, MAX_EDGES, MAX_HOPS = 8, 12, 6


def inputs(slug, arguments):
    common = {"size", "edges"}
    fields = common if slug == FOREST else common | {"origin", "target", "hops"}
    require(type(arguments) is dict and set(arguments) == fields,
            f"{slug}: unexpected argument fields")
    rows = arguments["edges"]
    require(type(rows) is list and len(rows) <= MAX_EDGES, "graph edge list length")
    edges = []
    for row in rows:
        require(type(row) is list and len(row) == 3, "graph edge triple")
        edges.append(tuple(map(integer, row)))
    size = integer(arguments["size"])
    vertex_args = () if slug == FOREST else tuple(
        integer(arguments[key]) for key in ("origin", "target", "hops")
    )
    return (size, edges, *vertex_args)


def valid_edges(size, edges):
    return all(0 <= start < size and 0 <= end < size for start, end, _ in edges)


def components(size, edges):
    adjacency = [set() for _ in range(size)]
    for source, target, _ in edges:
        adjacency[source].add(target)
        adjacency[target].add(source)
    unseen = set(range(size))
    partitions = []
    while unseen:
        first = min(unseen)
        reached = {first}
        work = [first]
        unseen.remove(first)
        while work:
            for following in adjacency[work.pop()] & unseen:
                unseen.remove(following)
                reached.add(following)
                work.append(following)
        partitions.append(frozenset(reached))
    return tuple(partitions)


def forest_oracle(size, edges):
    if not 0 <= size <= MAX_VERTICES:
        return "error size\n"
    if not valid_edges(size, edges):
        return "error endpoint\n"
    partition = components(size, edges)
    # Any subset with the same partition and exactly |V|-components edges
    # is a spanning forest. Enumerate it independently of the greedy order;
    # loops cannot satisfy this criterion and parallel edges remain distinct.
    needed = size - len(partition)
    values = (sum(edge[2] for edge in chosen)
              for chosen in combinations(edges, needed)
              if components(size, chosen) == partition)
    return f"ok {min(values)} {len(partition)}\n"


def min_plus(left, right):
    size = len(left)
    output = []
    for i in range(size):
        row = []
        for j in range(size):
            possibilities = (left[i][k] + right[k][j] for k in range(size)
                             if left[i][k] is not None and right[k][j] is not None)
            row.append(min(possibilities, default=None))
        output.append(row)
    return output


def hop_oracle(size, edges, origin, target, hops):
    if not 1 <= size <= MAX_VERTICES:
        return "error size\n"
    if not (0 <= origin < size and 0 <= target < size):
        return "error vertex\n"
    if not 0 <= hops <= MAX_HOPS:
        return "error hops\n"
    if not valid_edges(size, edges):
        return "error endpoint\n"
    result = [[0 if i == j else None for j in range(size)] for i in range(size)]
    power = [[None] * size for _ in range(size)]
    for i, j, weight in edges:
        previous = power[i][j]
        if previous is None or weight < previous:
            power[i][j] = weight
    # Repeated squaring in the min-plus algebra includes exactly the
    # requested edge count. None means no path, not a sentinel weight.
    remaining = hops
    while remaining:
        if remaining & 1:
            result = min_plus(result, power)
        remaining >>= 1
        if remaining:
            power = min_plus(power, power)
    cost = result[origin][target]
    return "none\n" if cost is None else f"some {cost}\n"


def expected_output(slug, arguments):
    oracle = forest_oracle if slug == FOREST else hop_oracle
    return oracle(*inputs(slug, arguments))


def render_harness(slug, arguments):
    size, edges, *other = inputs(slug, arguments)
    parts = ", ".join(f"({i}, {j}, {w})" for i, j, w in edges) if edges else "<tuple<integer, integer, integer>>"
    literal = f"[list: {parts}]"
    if slug == FOREST:
        call = f"exact_spanning_forest({size}, original)"
        printer = 'case Ok(v) { print("ok", v[0], v[1]); }'
    else:
        origin, target, hops = other
        call = f"minimum_exact_hop_walk({size}, original, {origin}, {target}, {hops})"
        printer = ('case Ok(v) { match on v { case None { print("none"); } '
                   'case Some(cost) { print("some", cost); } } }')
    return (f"bind original = {literal};\n"
            f"bind outcome = {call};\n"
            f"assert(original == {literal});\n"
            'match on outcome { case Err(e) { print("error", e); } '
            + printer + " }\n")


def forest_args(size, edges):
    return {"size": str(size), "edges": [list(map(str, edge)) for edge in edges]}


def hop_args(size, edges, origin, target, hops):
    return {**forest_args(size, edges), "origin": str(origin),
            "target": str(target), "hops": str(hops)}


def domains(slug):
    if slug == FOREST:
        topology = ((0, 1), (1, 2), (0, 2), (1, 1))
        for choices in product((None, -2, 0, 3), repeat=len(topology)):
            edges = tuple((*edge, weight) for edge, weight in zip(topology, choices)
                          if weight is not None)
            yield forest_args(3, edges)
        for size in (0, 1, 4, 8, -1, 9, MAXIMUM):
            yield forest_args(size, ())
            yield forest_args(size, ((0, 1, MAXIMUM),))
        yield forest_args(8, tuple((i, i + 1, MINIMUM) for i in range(7)))
        yield forest_args(8, tuple((i, i + 1, MAXIMUM) for i in range(7)))
        yield forest_args(3, ((0, 1, MAXIMUM), (0, 1, MINIMUM), (2, 2, MINIMUM)))
    elif slug == HOP:
        topology = ((0, 0), (0, 1), (1, 0), (1, 1))
        for choices in product((None, -2, 4), repeat=len(topology)):
            edges = tuple((*edge, weight) for edge, weight in zip(topology, choices)
                          if weight is not None)
            for origin, target in ((0, 0), (0, 1), (1, 0)):
                for hops in (0, 1, 2, 4):
                    yield hop_args(2, edges, origin, target, hops)
        for weight in (MINIMUM, MAXIMUM):
            for hops in range(MAX_HOPS + 1):
                yield hop_args(3, ((0, 1, weight), (1, 1, weight), (1, 2, weight)), 0, 2, hops)
        for bad in (MINIMUM, -1, MAX_HOPS + 1, MAXIMUM):
            yield hop_args(1, (), 0, 0, bad)
        yield hop_args(2, ((0, 2, 1),), 0, 1, 2)
    else:
        raise ValueError(slug)


MUTANTS = {
    FOREST: [
        ("prefer_heavy_edges", "triangle", "edges[i][2] < weight", "edges[i][2] > weight"),
        ("keep_cycle_or_self_loop", "negative_self_loop", "if x != y", "if x == y or x != y"),
        ("report_edge_count_as_components", "isolated", "Ok((total, components))",
         "Ok((total, size - components))"),
    ],
    HOP: [
        ("allow_fewer_hops", "unreachable_at_two", "var next = empty_row;", "var next = previous;"),
        ("reverse_edge_direction", "single_directed", "match on previous[edge[0]]",
         "match on previous[edge[1]]"),
        ("prefer_higher_cost", "parallel_edges", "if candidate < old", "if candidate > old"),
    ],
}
