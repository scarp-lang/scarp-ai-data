"""Replay five-vertex partial-order workflows against finite graph enumeration."""
import argparse
from functools import lru_cache
from itertools import combinations, permutations
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "forward-poset-alpha1"
FORMAT = "scarp-research-forward-poset/v1"
PREFIX = "scarp-forward-poset-"
LIMIT = 20
ARITY = {"count":1, "unrank":2, "reduction":1, "boundary":2}
VERTICES = tuple(range(5))
EDGE_ORDER = tuple(sorted(combinations(VERTICES, 2), key=lambda edge: (edge[1], edge[0])))
ORDERINGS = tuple(
    (int("".join(str(vertex + 1) for vertex in order)),
     sum(1 << idx for idx, (left, right) in enumerate(EDGE_ORDER) if order.index(left) < order.index(right)))
    for order in permutations(VERTICES)
)
MUTANTS = {
    "count": [
        ("drops_transitive_feasibility", "reversed_pairs_have_order",
         "(emitted & required) == required", "required >= 0"),
        ("never_seeds_complete_order", "unconstrained", ",0,0,0,1];", ",0,0,0,0];"),
    ],
    "unrank": [
        ("rejects_last_rank", "last_allowed", "if rank >= ways[0]", "if rank >= ways[0] - 1"),
        ("records_zero_based_digits", "first_allowed", "digits * 10 + vertex + 1", "digits * 10 + vertex"),
    ],
    "reduction": [
        ("keeps_redundant_direct_edges", "triangle", "(direct & ~implied) << offset", "direct << offset"),
        ("fails_to_add_implied_edges", "missing_chain_shortcut", "closure |= reachable << offset", "closure |= (direct + reachable * 0) << offset"),
    ],
    "boundary": [
        ("does_not_remove_predecessors_from_maxima", "triangle_ideal", "maximal &= ~required;", "maximal |= required;"),
        ("erases_missing_predecessor_witness", "triangle_nonideal", "Some((false, missing, 0))", "Some((false, 0, 0))"),
    ],
}

def vertex_mask(vertices):
    return sum(2 ** vertex for vertex in vertices)

@lru_cache(maxsize=1024)
def edges(graph):
    bits = format(graph, "010b")[::-1]
    return frozenset(edge for edge, bit in zip(EDGE_ORDER, bits) if bit == "1")

@lru_cache(maxsize=1024)
def orders(graph):
    # Lexical order is the standard ordering of permutations, independent of
    # the Scarp extension count or completion-block selection procedure.
    return tuple(code for code, compatible in ORDERINGS if graph & compatible == graph)

def has_path(edgeset, start, stop):
    queue = [start]
    seen = {start}
    for vertex in queue:
        for origin, target in edgeset:
            if origin != vertex or target in seen:
                continue
            if target == stop:
                return True
            seen.add(target)
            queue.append(target)
    return False

def reduction(graph):
    original = edges(graph)
    minimal = shortest = 0
    for index, edge in enumerate(EDGE_ORDER):
        if has_path(original, *edge):
            shortest |= 1 << index
        if edge in original and not has_path(original - {edge}, *edge):
            minimal |= 1 << index
    return minimal, shortest

def boundary(graph, subset):
    adjacency = edges(graph)
    included = {v for v in VERTICES if subset & (1 << v)}
    missing = {i for i, j in adjacency if j in included and i not in included}
    if missing:
        return False, vertex_mask(missing), 0
    maximal = {v for v in included if not any(has_path(adjacency, v, w) for w in included)}
    frontier = {v for v in set(VERTICES) - included if all(
        not has_path(adjacency, w, v) or w in included for w in VERTICES
    )}
    return True, vertex_mask(maximal), vertex_mask(frontier)

def safe_arguments(name, args):
    return name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name] and all(i64(a) for a in args)

def oracle(name, args):
    require(safe_arguments(name, args), "malformed signed poset arguments")
    graph, *rest = args
    if not 0 <= graph < 1024:
        return None
    if name == "count":
        return (len(orders(graph)),)
    if name == "reduction":
        return reduction(graph)
    extra, = rest
    if name == "unrank":
        valid = orders(graph)
        return (valid[extra],) if 0 <= extra < len(valid) else None
    return boundary(graph, extra) if 0 <= extra < 32 else None

def expected(name, args):
    outcome = oracle(name, args)
    if outcome is None:
        return "none"
    return "some " + " ".join(str(value).lower() for value in outcome)

def candidates(name):
    require(name in ARITY, "unknown poset task")
    bad_graphs = (I64_MIN, -1, 1024, I64_MAX)
    if ARITY[name] == 1:
        return [(graph,) for graph in (*range(1024), *bad_graphs)]
    if name == "boundary":
        # All subsets for sparse and varied dense masks, plus representative
        # subsets for every graph. Keep the native proof reasonably small.
        dense_sample = {0, 1, 3, 7, 127, 511, 1023, *range(17, 1024, 61)}
        rows = [(g, subset) for g in range(1024)
                for subset in (range(32) if g in dense_sample else (0, 1, 6, 13, 21, 30, 31))]
        invalid = (I64_MIN, -1, 32, I64_MAX)
    else:
        rows = []
        for g in range(1024):
            count = len(orders(g))
            ranks = range(count + 1) if g % 51 == 0 else sorted({0, (count - 1) // 2, count - 1, count})
            rows.extend((g, rank) for rank in ranks)
        invalid = (I64_MIN, -1, I64_MAX)
    return [*rows, *((graph, 0) for graph in bad_graphs), *((0, extra) for extra in invalid)]

def harness(name, args, index):
    require(safe_arguments(name, args), "unsafe poset harness argument")
    local = f"answer_{index}"
    label = f"{PREFIX}{index}"
    fields = {"count":"v", "unrank":"v", "reduction":"v[0], v[1]",
              "boundary":"v[0], v[1], v[2]"}[name]
    arguments = ", ".join(map(str, args))
    return (f"bind {local} = poset_{name}({arguments});\n"
            f'match on {local} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def records(root=DIRECTORY):
    return load_manifest(root, FORMAT, safe_arguments, expected, MUTANTS)

def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness, PREFIX, LIMIT,
                         "forward-poset", "scarp-forward-poset-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    evidence = verify(args.archive)
    content = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, result in evidence["tasks"].items():
        print(f"{name}: {result['explicit']['cases']} explicit, {result['generated']['cases']} generated, "
              f"{len(result['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
