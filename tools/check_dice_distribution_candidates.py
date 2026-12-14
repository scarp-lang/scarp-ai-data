"""Verify small weighted distributions by expanding the literal sample space."""
import argparse
from fractions import Fraction
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "dice-distribution-alpha1"
FORMAT = "scarp-research-dice-distribution/v1"
PREFIX = "dice-distribution-"
ARITIES = {"threshold": 3, "compare": 2, "unrank": 4, "dominance": 2}
MUTANTS = {
    "threshold": [
        ("strict_cut", "boundary", "x + y <= limit", "x + y < limit"),
        ("ignores_mass", "weighted", "mass(a, x) * mass(b, y)", "1"),
    ],
    "compare": [
        ("ties_to_lower", "equal", "if x < y", "if x <= y"),
        ("drops_gt", "greater", "if x > y", "if x < y"),
    ],
    "unrank": [
        ("includes_rank_end", "rank_end", "rank < weight", "rank <= weight"),
        ("skips_weighted_prefix", "second_pair", "rank -= weight", "rank -= 1"),
    ],
    "dominance": [
        ("strict_dominance", "equivalent", "a_prefix * b_total > b_prefix * a_total",
         "a_prefix * b_total >= b_prefix * a_total"),
        ("forget_normalization", "normalization", "b_prefix * a_total > a_prefix * b_total",
         "b_prefix > a_prefix"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

@lru_cache(maxsize=63)
def outcomes(word):
    return tuple(face for face in range(3) for _ in range(word // 4**face % 4))

def output(*fields):
    return "some " + " ".join(map(str, fields))

def expected(name, args):
    require(safe(name, args), "unsafe weighted-distribution invocation")
    a, b, *tail = args
    if not (0 < a < 64 and 0 < b < 64):
        return "none"
    left, right = outcomes(a), outcomes(b)
    pairs = list(product(left, right))
    if name == "threshold":
        return output(sum(x + y <= tail[0] for x, y in pairs), len(pairs))
    if name == "compare":
        return output(*(sum((x > y) - (x < y) == mark for x, y in pairs)
                        for mark in (-1, 0, 1)))
    if name == "unrank":
        target, rank = tail
        matching = sorted((x, y) for x, y in pairs if x + y == target)
        return output(*matching[rank]) if 0 <= rank < len(matching) else "none"
    left_cdf = [Fraction(sum(x <= bound for x in left), len(left)) for bound in range(3)]
    right_cdf = [Fraction(sum(y <= bound for y in right), len(right)) for bound in range(3)]
    return output(int(all(x <= y for x, y in zip(left_cdf, right_cdf))),
                  int(all(y <= x for x, y in zip(left_cdf, right_cdf))))

def candidates(name):
    edge = [I64_MIN, -1, 0, 1, 3, 4, 5, 15, 16, 17, 21, 42, 63, 64, I64_MAX]
    dense = list(product(range(1, 64), repeat=2))
    rng = Random(6251)
    if name in ("compare", "dominance"):
        return list(dict.fromkeys(dense + list(product(edge, repeat=2))))
    if name == "threshold":
        return list(dict.fromkeys([(*p, i) for p in product(edge, repeat=2)
                                   for i in (I64_MIN, -1, 0, 1, 2, 3, 4, 5, I64_MAX)]
                                  + [(*p, rng.randrange(-1, 6)) for p in dense]))
    rows = []
    for a, b in dense[::7]:
        for target in range(5):
            count = sum(x + y == target for x, y in product(outcomes(a), outcomes(b)))
            for rank in sorted({0, count // 2, count - 1, count}):
                rows.append((a, b, target, rank))
    rows.extend((a, b, 2, rank) for a, b in product(edge, repeat=2)
                for rank in (0, I64_MIN, I64_MAX))
    return list(dict.fromkeys(rows))

def harness(name, args, i):
    require(safe(name, args), "unsafe harness arguments")
    symbol = f"{PREFIX}{i}"
    params = ", ".join(map(str, args))
    fields = ", ".join(f"v[{index}]" for index in range(3 if name == "compare" else 2))
    return (f"bind candidate_{i} = dice_{name}({params});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         32, "dice-distribution", "scarp-dice-distribution-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    encoded = json.dumps(verify(args.archive), sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as file:
        file.write(encoded)
    print("report sha256:", sha256(encoded.encode()))

if __name__ == "__main__":
    main()
