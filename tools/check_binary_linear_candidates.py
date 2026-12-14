"""Qualify exact small F2 linear algebra using finite spaces and function tables."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "binary-linear-alpha1"
FORMAT = "scarp-research-binary-linear/v1"
PREFIX = "binary-linear-"
ARITIES = {"rref": 1, "kernel": 1, "solve": 2, "inverse": 1}
MUTANTS = {
    "rref": [
        ("fails_to_remove_entries_above_pivot", "clear_above",
         "if index != rank and vector_bit(other, column) == 1",
         "if index > rank and vector_bit(other, column) == 1"),
        ("forgets_last_pivot_column", "last_column", "while column < 3", "while column < 2"),
    ],
    "kernel": [
        ("excludes_the_zero_vector", "identity", "var x = 0", "var x = 1"),
        ("drops_the_final_null_vector", "all_null", "while x < 8", "while x < 7"),
    ],
    "solve": [
        ("keeps_latest_witness", "many_solutions", "if count == 0", "if count >= 0"),
        ("returns_nonzero_default", "infeasible", "var first = -1", "var first = 0"),
    ],
    "inverse": [
        ("encodes_input_not_the_transform", "nontrivial",
         "row(reduction[1], j, 6) >> 3", "row(matrix, j, 3)"),
        ("drops_last_inverse_row", "identity", "while j < 3 {\n        inverse",
         "while j < 2 {\n        inverse"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (list, tuple))
            and len(args) == ARITIES[name] and all(i64(v) for v in args))

def pack(rows):
    return sum(row * 8 ** i for i, row in enumerate(rows))

def row_list(matrix):
    return tuple(matrix // 8 ** i % 8 for i in range(3))

def row_space(matrix):
    a, b, c = row_list(matrix)
    return {0, a, b, c, a ^ b, a ^ c, b ^ c, a ^ b ^ c}

def pivot(row):
    return next(i for i in range(3) if row & (1 << i))

def canonical_basis(matrix):
    # Find the lexicographically minimal independent basis ordered by
    # leading coordinate with unique unit columns. No row operations.
    space = row_space(matrix)
    pivots = sorted({pivot(r) for r in space - {0}})
    basis = [next(r for r in sorted(space) if all(
        bool(r & (1 << x)) == (x == column) for x in pivots)) for column in pivots]
    return len(basis), pack(basis)

@lru_cache(maxsize=512)
def table(matrix):
    return tuple(sum(((r & v).bit_count() % 2) << i
                     for i, r in enumerate(row_list(matrix))) for v in range(8))

def expected(name, args):
    require(safe(name, args), "unsafe invocation")
    matrix = args[0]
    if not 0 <= matrix < 512:
        return "none"
    if name == "rref":
        rank, rref = canonical_basis(matrix)
        return f"some {rank} {rref}"
    outputs = table(matrix)
    if name == "kernel":
        result = sum(1 << v for v, answer in enumerate(outputs) if not answer)
        return f"some {result}"
    if name == "solve":
        rhs = args[1]
        if not 0 <= rhs < 8:
            return "none"
        solutions = [v for v, output in enumerate(outputs) if output == rhs]
        return f"some {len(solutions)} {min(solutions, default=-1)}"
    if len(set(outputs)) < 8:
        return "none"
    inverse_columns = [outputs.index(1 << i) for i in range(3)]
    inverse_rows = [sum(((v >> i) & 1) << j for j, v in enumerate(inverse_columns))
                    for i in range(3)]
    return f"some {pack(inverse_rows)}"

def candidates(name):
    invalid = [I64_MIN, -1, 512, I64_MAX]
    if name != "solve":
        return [(m,) for m in (*range(512), *invalid)]
    valid = list(product(range(512), range(8)))
    return valid + [(m, 0) for m in invalid] + [(0, rhs) for rhs in (I64_MIN, -1, 8, I64_MAX)]

def harness(name, args, i):
    require(safe(name, args), "unsafe candidate")
    symbol = f"{PREFIX}{i}"
    arguments = ", ".join(map(str, args))
    fields = "v[0], v[1]" if name in {"rref", "solve"} else "v"
    return (f"bind candidate_{i} = binary_{name}({arguments});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         20, "binary-linear", "scarp-binary-linear-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    evidence = verify(args.archive)
    encoded = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(encoded)
    print("report sha256:", sha256(encoded.encode()))

if __name__ == "__main__":
    main()
