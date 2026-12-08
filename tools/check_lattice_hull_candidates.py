"""Verify finite lattice geometry against supporting lines and triangle containment."""
import argparse
from functools import lru_cache
from itertools import combinations, combinations_with_replacement, permutations, product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "lattice-hull-alpha1"
ARITY = {"vertices":1, "pick":1, "location":3, "diameter":1}
PREFIX = "scarp-lattice-hull-"
LIMIT = 20
GRID = tuple(product(range(3), repeat=2))
MUTANTS = {
    "vertices": [
        ("keeps_collinear_middle", "three_on_one_line",
         "size >= 2 and turn(stack[size-2], stack[size-1], point) <= 0",
         "size >= 2 and turn(stack[size-2], stack[size-1], point) < 0"),
        ("drops_last_corner", "square_with_interior", "while i < n {", "while i < n - 1 {"),
    ],
    "pick": [
        ("drops_closing_edge", "full_grid", "while i < n {", "while i < n - 1 {"),
        ("conflates_gcd_with_single_boundary_point", "wide_square",
         "boundary += lattice_gcd(px(b)-px(a), py(b)-py(a));", "boundary += 1;"),
    ],
    "location": [
        ("treats_polygon_boundary_as_inside", "boundary_edge",
         "if sign == 0 { classification = 1; }", "if sign == 0 { classification = 2; }"),
        ("uses_infinite_support_line", "collinear_but_past_segment",
         "cross_half(a,b,x2,y2) == 0 and dot <= 0", "cross_half(a,b,x2,y2) == 0"),
    ],
    "diameter": [
        ("reverses_lexicographic_tie_break", "square_equal_diagonals", "key < winner", "key > winner"),
        ("uses_manhattan_distance", "square_equal_diagonals",
         "bind square = dx*dx + dy*dy;", "bind square = magnitude(dx) + magnitude(dy);"),
    ],
}

def determinant(o, a, b):
    return ((a[0] - o[0]) * (b[1] - o[1])) - ((a[1] - o[1]) * (b[0] - o[0]))

def segment_includes(a, b, p):
    return determinant(a, b, p) == 0 and all(min(i, j) <= k <= max(i, j) for i, j, k in zip(a, b, p))

@lru_cache(maxsize=512)
def original(mask):
    return tuple(i for i in range(9) if mask & 2 ** i)

@lru_cache(maxsize=512)
def supports(mask):
    # Instead of scanning a chain, inspect every oriented point pair.
    # It defines a hull edge exactly when all points lie to its left
    # or within the entire collinear edge segment.
    points = tuple(GRID[i] for i in original(mask))
    return tuple((a, b) for a, b in permutations(points, 2) if all(
        determinant(a, b, p) > 0 or segment_includes(a, b, p) for p in points
    ))

def scale(p):
    return tuple(2 * coordinate for coordinate in p)

def triangle_contains(a, b, c, p):
    if determinant(a, b, c) == 0:
        return False
    marks = (determinant(a, b, p), determinant(b, c, p), determinant(c, a, p))
    return min(marks) >= 0 or max(marks) <= 0

@lru_cache(maxsize=512)
def triangles(mask):
    return tuple(combinations((scale(GRID[i]) for i in original(mask)), 3))

def location(mask, half_grid_point):
    indices = original(mask)
    if len(indices) <= 1:
        return int(bool(indices) and scale(GRID[indices[0]]) == half_grid_point)
    if any(segment_includes(scale(a), scale(b), half_grid_point) for a, b in supports(mask)):
        return 1
    return 2 if any(triangle_contains(a, b, c, half_grid_point) for a, b, c in triangles(mask)) else 0

def safe_arguments(name, args):
    return (name in ARITY and type(args) in (tuple, list) and len(args) == ARITY[name]
            and all(i64(a) for a in args))

def oracle(name, args):
    require(safe_arguments(name, args), "malformed lattice hull arguments")
    mask, *more = args
    if not 0 <= mask < 512:
        return None
    points = original(mask)
    if name == "location":
        return (location(mask, tuple(more)),) if all(0 <= coord <= 4 for coord in more) else None
    if name == "diameter":
        if not points:
            return None
        pairs = combinations_with_replacement(points, 2)
        score, left, right = min(
            (-sum((a - b)**2 for a, b in zip(GRID[left], GRID[right])), left, right)
            for left, right in pairs
        )
        return -score, left, right
    edges = supports(mask)
    if name == "vertices":
        endpoint_indices = (set(GRID.index(p) for edge in edges for p in edge)
                            if edges else set(points))
        return len(endpoint_indices), sum(2 ** index for index in endpoint_indices)
    marks = [location(mask, scale(p)) for p in GRID]
    area_times_two = sum(determinant((0, 0), a, b) for a, b in edges)
    return area_times_two, marks.count(1), marks.count(2)

def expected(name, args):
    output = oracle(name, args)
    return "none" if output is None else "some " + " ".join(map(str, output))

def candidates(name):
    bad = (I64_MIN, -1, 512, I64_MAX)
    if name == "location":
        return list(product(range(512), range(5), range(5))) + [
            args for value in bad for args in ((value, 0, 0), (1, value, 1), (1, 1, value))
        ]
    return [(mask,) for mask in (*range(512), *bad)]

def harness(name, args, row):
    require(safe_arguments(name, args), "unsafe lattice hull arguments")
    fields = "v[0], v[1]" if name == "vertices" else (
        "v" if name == "location" else "v[0], v[1], v[2]"
    )
    label = f"{PREFIX}{row}"
    call = ", ".join(map(str, args))
    return (f"bind actual_{row} = geom_{name}({call});\n"
            f'match on actual_{row} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def records(root=DIRECTORY):
    return load_manifest(root, "scarp-research-lattice-hull/v1", safe_arguments, expected, MUTANTS)

def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness, PREFIX, LIMIT,
                         "lattice-hull", "scarp-lattice-hull-native-evidence/v1")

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
