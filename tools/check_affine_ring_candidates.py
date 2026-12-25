"""Replay exact affine transformations over Z/12 using independent finite-function oracles."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "affine-ring-alpha1"
FORMAT = "scarp-research-affine-ring/v1"
PREFIX = "scarp-affine-ring-"
LIMIT = 48
ARITY = {"power":3, "orbit":3, "inverse":2, "fiber":3}
DOMAIN = tuple(range(12))
EXTREMES = (I64_MIN, -1, 12, I64_MAX)
MUTANTS = {
    "power": [
        ("ignores_translation", "translation", "var delta = b;", "var delta = 0;"),
        ("wrong_zero_power", "zero_exponent", "var multiplier = 1;", "var multiplier = 0;"),
    ],
    "orbit": [
        ("drops_tail", "transient_to_nonzero_cycle", "tail += 1;", "tail += 0;"),
        ("drops_entry", "nonzero_fixed_point", "Some((tail, cycle, slow))", "Some((tail, cycle, 0))"),
    ],
    "inverse": [
        ("opposite_translation", "translated_unit", "normalize(-b * multiplier, 12)", "normalize(b * multiplier, 12)"),
        ("rejects_all_units", "identity", "coefficients[0] != 1", "coefficients[0] == 1"),
    ],
    "fiber": [
        ("incorrect_empty_as_singleton", "empty_nonunit", "Some((0, 0))", "Some((1, 1))"),
        ("drops_solution_offset", "shifted_nonunit", "first + i * spacing", "i * spacing"),
    ],
}

@lru_cache(maxsize=144)
def table(a, b):
    return tuple((a * x + b) % 12 for x in DOMAIN)

@lru_cache(maxsize=1728)
def trace(a, b, seed):
    path = []
    x = seed
    function = table(a, b)
    while x not in path:
        path.append(x)
        x = function[x]
    return tuple(path), path.index(x)

def iterate(a, b, seed, steps):
    path, repeat = trace(a, b, seed)
    if steps < len(path):
        return path[steps]
    return path[repeat + (steps - repeat) % (len(path) - repeat)]

def safe_arguments(name, args):
    return name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name] and all(i64(a) for a in args)

def oracle(name, args):
    require(safe_arguments(name, args), "malformed signed affine arguments")
    a, b, *rest = args
    if a not in DOMAIN or b not in DOMAIN:
        return None
    if name == "power":
        exponent, = rest
        if exponent < 0:
            return None
        offset = iterate(a, b, 0, exponent)
        return (iterate(a, b, 1, exponent) - offset) % 12, offset
    if name == "inverse":
        function = table(a, b)
        if len(set(function)) != 12:
            return None
        offset = function.index(0)
        return (function.index(1) - offset) % 12, offset
    x, = rest
    if x not in DOMAIN:
        return None
    if name == "orbit":
        path, repeat = trace(a, b, x)
        return repeat, len(path) - repeat, path[repeat]
    points = tuple(i for i, value in enumerate(table(a, b)) if value == x)
    return len(points), sum(2 ** i for i in points)

def expected(name, args):
    outcome = oracle(name, args)
    if outcome is None:
        return "none"
    return "some " + " ".join(map(str, outcome))

def candidates(name):
    require(name in ARITY, "unknown affine task")
    if name == "inverse":
        return list(product(DOMAIN, repeat=2)) + [
            args for bad in EXTREMES for args in ((bad, 1), (1, bad))
        ]
    variable = (0, 1, 2, 3, 4, 7, 12, 19, 64, I64_MAX - 1, I64_MAX) if name == "power" else DOMAIN
    invalid_extra = (I64_MIN, -1) if name == "power" else EXTREMES
    return (list(product(DOMAIN, DOMAIN, variable))
            + [args for bad in EXTREMES for args in ((bad, 1, 0), (1, bad, 0))]
            + [(1, 1, bad) for bad in invalid_extra])

def harness(name, args, index):
    require(name in ARITY and len(args) == ARITY[name] and all(i64(value) for value in args),
            "unsafe affine harness argument")
    local = f"answer_{index}"
    label = f"{PREFIX}{index}"
    fields = "v[0], v[1], v[2]" if name == "orbit" else "v[0], v[1]"
    arguments = ", ".join(map(str, args))
    return (f"bind {local} = affine_{name}({arguments});\n"
            f'match on {local} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def records(root=DIRECTORY):
    return load_manifest(root, FORMAT, safe_arguments, expected, MUTANTS)

def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness, PREFIX, LIMIT,
                         "affine-ring", "scarp-affine-ring-native-evidence/v1")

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
