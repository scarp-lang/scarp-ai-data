"""Replay exact 4x4 binary-geometry research tasks on the pinned compiler."""
import argparse
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

ROOT = Path(__file__).resolve().parents[1] / "research" / "binary-rectangles-alpha1"
SCHEMA = "scarp-research-binary-rectangles/v1"
PREFIX = "binary-rectangles-"
LIMIT = 24

MUTANTS = {
    "solid": [
        ("ignores_last_row", "last_cell", "while bottom < 4 {", "while bottom < 3 {"),
        ("joins_runs_across_gaps", "gapped_row", "else { run = 0; }", "else { run += 0; }"),
    ],
    "largest": [
        ("prefers_later_witness", "gapped_row", "key < best_key", "key > best_key"),
        ("ignores_height", "left_column", "(bottom-top+1)*(end-left)", "end-left"),
    ],
    "corners": [
        ("uses_row_union", "diagonal_pair", "rect_row(mask,first) & rect_row(mask,second)",
         "rect_row(mask,first) | rect_row(mask,second)"),
        ("allows_repeated_column", "left_column", "shared*(shared-1)/2", "shared*(shared+1)/2"),
    ],
    "maximal": [
        ("omits_downward_extension", "full_grid", "not grows_up and not grows_down", "not grows_up"),
        ("omits_upward_extension", "offset_column", "not grows_up and not grows_down", "not grows_down"),
    ],
}

def rectangle_catalogue():
    """Use direct coordinate products instead of row-mask intersections."""
    rectangles = []
    for top in range(4):
        for left in range(4):
            for bottom in range(top, 4):
                for right in range(left, 4):
                    cells = frozenset((r, c) for r in range(top, bottom + 1)
                                      for c in range(left, right + 1))
                    coordinates = top, left, bottom, right
                    key = sum(value * 4**(3 - i) for i, value in enumerate(coordinates))
                    rectangles.append((key, cells))
    return tuple(rectangles)

CATALOGUE = rectangle_catalogue()
SUPERSETS = {key: tuple(other for other, wider in CATALOGUE if cells < wider)
             for key, cells in CATALOGUE}

def accepts(name, args):
    return (name in MUTANTS and type(args) in (tuple, list)
            and len(args) == 1 and i64(args[0]))

@lru_cache(maxsize=8192)
def occupied(mask):
    return frozenset((r, c) for r in range(4) for c in range(4) if mask & (1 << (4*r+c)))

@lru_cache(maxsize=8192)
def solid_rectangles(mask):
    points = occupied(mask)
    return tuple((key, len(cells)) for key, cells in CATALOGUE if cells <= points)

def solve(name, args):
    require(accepts(name, args), "unsafe binary rectangle input")
    mask, = args
    if not 0 <= mask < 65536:
        return None
    if name == "corners":
        points = occupied(mask)
        # Opposite corners sorted by row are unique; reconstruct the other
        # two points directly. No column popcount or band scan is reused.
        return (sum(row_a < row_b and col_a < col_b
                    and (row_a, col_b) in points and (row_b, col_a) in points
                    for (row_a, col_a) in points for (row_b, col_b) in points),)
    valid = solid_rectangles(mask)
    if name == "solid":
        return (len(valid),)
    if name == "largest":
        if not valid:
            return None
        key, area = min(valid, key=lambda pair: (-pair[1], pair[0]))
        return area, key
    keys = {key for key, _ in valid}
    return (sum(not keys.intersection(SUPERSETS[key]) for key in keys),)

def expected(name, args):
    answer = solve(name, args)
    if answer is None:
        return "none"
    return "some " + " ".join(map(str, answer))

def transpose(mask):
    return sum(1 << (4*c+r) for r, c in occupied(mask))

def candidates(name):
    # Exhaust the six two-row subgrids, then exercise alternating,
    # transposed, high-density, and deterministic mixed occupancy.
    sparse = {((pattern & 15) << (4*top)) | ((pattern >> 4) << (4*bottom))
              for top, bottom in combinations(range(4), 2) for pattern in range(256)}
    selected = sparse | {transpose(mask) for mask in sparse}
    selected |= {65535 ^ bits for bits in selected if len(occupied(bits)) <= 2}
    selected |= {(start * 40503 + 17337) & 65535 for start in range(512)}
    selected |= {0, 1, 65535, 0xa5a5, 0x5a5a, 0x6996}
    return [(mask,) for mask in [*sorted(selected), I64_MIN, -1, 65536, I64_MAX]]

def harness(name, args, row):
    require(accepts(name, args), "invalid binary rectangle harness input")
    mask, = args
    suffix = "v[0], v[1]" if name == "largest" else "v"
    label = f"{PREFIX}{row}"
    return (f"bind actual_{row} = rect_{name}({mask});\n"
            f'match on actual_{row} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {suffix}); }} }}\n')

def records(root=ROOT):
    return load_manifest(root, SCHEMA, accepts, expected, MUTANTS)

def verify(archive, root=ROOT):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness,
                         PREFIX, LIMIT, "binary-rectangles", SCHEMA + "-native")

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
