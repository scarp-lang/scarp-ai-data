"""Verify fixed-size matrix chain plans by independent tree enumeration."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "matrix-chain-alpha1"
FORMAT = "scarp-research-matrix-chain/v1"
PREFIX = "matrix-chain-"
ARITIES = {"optimum": 1, "splits": 1, "feasible": 2, "select": 2}
MUTANTS = {
    "optimum": [
        ("missing_first", "all_equal", "var i = 0", "var i = 1"),
        ("counts_only_strictly_worse", "asymmetric", "costs[i] == best", "costs[i] > best"),
    ],
    "splits": [
        ("wrong_split_bit", "all_equal", "top_split(i) - 1", "top_split(i)"),
        ("drops_last_two", "all_equal", "while i < 5 {\n        if costs[i] == best",
         "while i < 3 {\n        if costs[i] == best"),
    ],
    "feasible": [
        ("strict_budget", "boundary", "costs[i] <= budget", "costs[i] < budget"),
        ("skips_plan_zero", "all", "var i = 0", "var i = 1"),
    ],
    "select": [
        ("one_based_rank", "first", "var left = rank", "var left = rank - 1"),
        ("ranks_nonoptimal", "skip", "if costs[i] == best", "if costs[i] >= best"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

@lru_cache(maxsize=1024)
def tree_costs(word):
    dims = [1 + (word // 4**i) % 4 for i in range(5)]
    def trees(begin, end):
        if end - begin == 1:
            return [(0, 0)]
        options = []
        for root in range(end - 1, begin, -1):
            join = dims[begin] * dims[root] * dims[end]
            for lhs, _ in trees(begin, root):
                for rhs, _ in trees(root, end):
                    options.append((lhs + rhs + join, root))
        return options
    steps = trees(0,4)
    # Recursive split-descending order gives plan ordinals exactly as documented.
    return tuple(steps)

def some(*values):
    return "some " + " ".join(map(str, values))

def expected(name, args):
    require(safe(name, args), "unsafe matrix-chain input")
    word, *parameter = args
    if not 0 <= word < 1024:
        return "none"
    plans = tree_costs(word)
    cost = min(price for price, _ in plans)
    optima = [(i, split) for i, (price, split) in enumerate(plans) if price == cost]
    if name == "optimum":
        return some(cost, len(optima))
    if name == "splits":
        return some(sum(2 ** (root - 1) for root in {root for _, root in optima}))
    if name == "select":
        rank = parameter[0]
        return some(*optima[rank]) if 0 <= rank < len(optima) else "none"
    valid = [i for i, (price, _) in enumerate(plans) if price <= parameter[0]]
    return some(len(valid), sum(2**i for i in valid))

def candidates(name):
    invalid = (I64_MIN, -1, 1024, I64_MAX)
    if name in ("optimum", "splits"):
        return [(word,) for word in (*range(1024), *invalid)]
    rng = Random(20136)
    rows = []
    for word in range(1024):
        plans = tree_costs(word)
        if name == "select":
            cheapest = min(price for price, _ in plans)
            count = sum(price == cheapest for price, _ in plans)
            values = {0, count - 1, count, rng.randrange(-1, 7)}
        else:
            values = {price + offset for price, _ in plans for offset in (-1,0,1)}
            values.add(rng.randrange(1,193))
        rows.extend((word, value) for value in sorted(values))
    rows.extend((word, bound) for word in invalid for bound in (I64_MIN,0,I64_MAX))
    rows.extend((word, bound) for word in (0,1,20,681,1023) for bound in (I64_MIN,I64_MAX))
    return list(dict.fromkeys(rows))

def harness(name, args, i):
    require(safe(name, args), "unsafe harness arguments")
    label = f"{PREFIX}{i}"
    params = ", ".join(map(str,args))
    fields = "value" if name == "splits" else "value[0], value[1]"
    return (f"bind candidate_{i} = chain_{name}({params});\n"
            f'match on candidate_{i} {{ case None {{ print("{label} none"); }} '
            f'case Some(value) {{ print("{label} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         28, "matrix-chain", "scarp-matrix-chain-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = json.dumps(verify(args.archive), sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(report)
    print("report sha256:", sha256(report.encode()))

if __name__ == "__main__":
    main()
