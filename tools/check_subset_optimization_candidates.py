"""Qualify finite subset optimization against combination enumeration."""
import argparse
from functools import lru_cache
from itertools import combinations, groupby, product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "subset-optimization-alpha1"
FORMAT = "scarp-research-subset-optimization/v1"
PREFIX = "subset-optimization-"
ARITIES = {"target": 2, "partition": 1, "knapsack": 3, "pareto": 2}
SUBSETS = tuple(s for size in range(5) for s in combinations(range(4), size))
MUTANTS = {
    "target": [
        ("ignores_signed_bias", "negative", " - 3 * size", ""),
        ("chooses_last_equal_cardinality", "tied_minimum", "if size < best", "if size <= best"),
    ],
    "partition": [
        ("double_counts_side_labels", "zero", "if mask % 2 == 1", "if mask >= 0"),
        ("excludes_balanced_partitions", "exact_balance", "if magnitude == minimum", "if magnitude <= minimum and magnitude > 0"),
    ],
    "knapsack": [
        ("rejects_at_capacity", "exact_capacity", "if weight <= capacity", "if weight < capacity"),
        ("prefers_heavier_tie", "lighter_tie", "weight < optimum_weight", "weight > optimum_weight"),
    ],
    "pareto": [
        ("treats_equal_as_dominance", "identical", " and (wa < wc or va > vc)", ""),
        ("requires_both_strict", "same_cost", "(wa < wc or va > vc)", "(wa < wc and va > vc)"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

def mask(items):
    return sum(1 << i for i in items)

@lru_cache(maxsize=4096)
def unpack(packed):
    return tuple((packed >> (3 * i)) & 7 for i in range(4))

def members(weights, values):
    w, v = unpack(weights), unpack(values)
    return [(sum(w[i] for i in s), sum(v[i] for i in s), mask(s)) for s in SUBSETS]

def expected(name, args):
    require(safe(name, args), "unsafe optimization invocation")
    w = args[0]
    if not 0 <= w < 4096:
        return "none"
    if name == "target":
        target = args[1]
        if not -12 <= target <= 16:
            return "none"
        weights = tuple(v - 3 for v in unpack(w))
        winners = [(len(s), mask(s)) for s in SUBSETS if sum(weights[i] for i in s) == target]
        size, quality = min(winners, default=(-1, -1))
        return f"some {len(winners)} {size} {quality}"
    if name == "partition":
        weights = unpack(w)
        score = [(abs(sum(weights[i] if i in s else -weights[i] for i in range(4))), mask(s))
                 for s in SUBSETS if 0 in s]
        minimum, witness = min(score)
        return f"some {minimum} {sum(d == minimum for d, _ in score)} {witness}"
    v = args[1]
    if not 0 <= v < 4096:
        return "none"
    all_rows = members(w, v)
    if name == "knapsack":
        capacity = args[2]
        if not 0 <= capacity <= 28:
            return "none"
        neg_value, weight, witness = min((-value, weight, label)
                                         for weight, value, label in all_rows if weight <= capacity)
        return f"some {-neg_value} {weight} {witness}"
    answer, best_lighter = 0, -1
    for _, group in groupby(sorted(all_rows), key=lambda row: row[0]):
        at_weight = list(group)
        maximum = max(row[1] for row in at_weight)
        if maximum > best_lighter:
            answer |= sum(1 << label for _, value, label in at_weight if value == maximum)
            best_lighter = maximum
    return f"some {answer}"

def candidates(name):
    rng = Random(120839)
    examples = (0, 1, 7, 8, 15, 63, 64, 73, 200, 511, 512, 585, 2048, 4095)
    invalid = (I64_MIN, -1, 4096, I64_MAX)
    spread = rng.sample(range(4096), 512)
    if name == "partition":
        return [(v,) for v in dict.fromkeys((*examples, *spread, *invalid))]
    if name == "target":
        rows = list(product(examples, range(-12, 17)))
        rows.extend((w, rng.randrange(-12, 17)) for w in spread)
        rows.extend((bad, 0) for bad in invalid)
        rows.extend((0, bad) for bad in (I64_MIN, -13, 17, I64_MAX))
    else:
        rows = list(product(examples, repeat=2))
        rows.extend((w, rng.randrange(4096)) for w in spread)
        rows.extend((x, 0) for x in invalid)
        rows.extend((0, x) for x in invalid)
        if name == "knapsack":
            rows = [(w, v, rng.randrange(29)) for w, v in rows]
            rows.extend((0, 0, cap) for cap in (I64_MIN, -1, 29, I64_MAX))
            rows.extend((w, v, cap) for w, v in ((0, 4095), (585, 4095), (4095, 4095))
                        for cap in range(29))
    return list(dict.fromkeys(rows))

def harness(name, args, i):
    require(safe(name, args), "unsafe candidate")
    symbol = f"{PREFIX}{i}"
    arguments = ", ".join(map(str, args))
    fields = "v" if name == "pareto" else "v[0], v[1], v[2]"
    return (f"bind candidate_{i} = subset_{name}({arguments});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         8, "subset-optimization", "scarp-subset-optimization-evidence/v1")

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
