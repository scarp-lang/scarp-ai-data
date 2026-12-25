"""Verify bounded weighted edit alignment on the published Scarp compiler."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "edit-alignment-alpha1"
FORMAT = "scarp-research-edit-alignment/v1"
PREFIX = "scarp-edit-alignment-"
LIMIT = 28
WORDS = tuple(word for size in range(4) for word in product(range(3), repeat=size))
WEIGHTS = ((1, 1, 1), (2, 1, 3), (1, 2, 1), (0, 1, 3))
ARITY = {"distance": 3, "count": 3, "unrank": 4, "sensitivity": 3}
MUTANTS = {
    "distance": (
        ("returns_optimal_script_count", "both_empty",
         "return new option<integer>::Some(table[0][0]);",
         "return new option<integer>::Some(table[1][0]);"),
        ("ignores_profile", "costly_deletion",
         "bind table = edit_table(a, b, profile, false);",
         "bind table = edit_table(a, b, 0, false);"),
    ),
    "count": (
        ("omits_empty_alignment", "both_empty",
         "if i == na and j == nb { cost = 0; count = 1; }",
         "if i == na and j == nb { cost = 0; count = 0; }"),
        ("discards_other_tied_branches", "three_way_tie",
         "if trial == cost { count += ways[cell + 5]; }",
         "if trial == cost { count = ways[cell + 5]; }"),
    ),
    "unrank": (
        ("rejects_last_optimum", "last_tied",
         "rank >= ways[0]", "rank >= ways[0] - 1"),
        ("always_chooses_first", "second_tied",
         "var remaining = rank;", "var remaining = 0;"),
    ),
    "sensitivity": (
        ("uses_reversed_penalty", "single_mismatch",
         "restricted[0][0] - ordinary[0][0]", "ordinary[0][0] - restricted[0][0]"),
        ("still_allows_substitution", "two_mismatches",
         "bind restricted = edit_table(a, b, profile, true);",
         "bind restricted = edit_table(a, b, profile, false);"),
    ),
}


def accepts(name, args):
    return (name in ARITY and type(args) in (tuple, list)
            and len(args) == ARITY[name] and all(i64(value) for value in args))


@lru_cache(maxsize=16)
def script_inventory(left, right):
    """Enumerate every monotone edit script; no costs or optimization in this recurrence."""
    if left == right == 0:
        return ((),)
    scripts = ()
    for operation, di, dj in ((1, 1, 1), (2, 1, 0), (3, 0, 1)):
        if di <= left and dj <= right:
            scripts += tuple((operation, *rest)
                             for rest in script_inventory(left - di, right - dj))
    return scripts


def evaluate(script, left, right, profile):
    """Replay a script left-to-right and distinguish mismatch diagonals."""
    deletion, insertion, substitution = WEIGHTS[profile]
    i = j = code = cost = 0
    replaced = False
    for operation in script:
        code = code * 4 + operation
        if operation == 1:
            if left[i] != right[j]:
                cost += substitution
                replaced = True
            i += 1
            j += 1
        elif operation == 2:
            cost += deletion
            i += 1
        else:
            cost += insertion
            j += 1
    assert (i, j) == (len(left), len(right))
    return cost, code, replaced


@lru_cache(maxsize=6400)
def solve(a, b, profile):
    left, right = WORDS[a], WORDS[b]
    candidates = [evaluate(script, left, right, profile)
                  for script in script_inventory(len(left), len(right))]
    optimum = min(cost for cost, _, _ in candidates)
    optimal_scripts = tuple(code for cost, code, _ in candidates if cost == optimum)
    alternative = min(cost for cost, _, replaced in candidates if not replaced)
    return optimum, optimal_scripts, alternative - optimum


def oracle(name, args):
    require(accepts(name, args), "unsafe alignment arguments")
    a, b, profile = args[:3]
    if not (0 <= a < len(WORDS) and 0 <= b < len(WORDS) and 0 <= profile < len(WEIGHTS)):
        return None
    distance, scripts, sensitivity = solve(a, b, profile)
    if name == "distance":
        return distance
    if name == "count":
        return len(scripts)
    if name == "sensitivity":
        return sensitivity
    rank = args[3]
    return scripts[rank] if 0 <= rank < len(scripts) else None


def expected(name, args):
    value = oracle(name, args)
    return "none" if value is None else f"some {value}"


def candidates(name):
    shorter = list(product(range(13), repeat=2))
    longer = [(code, other) for code in range(13, 40)
              for other in sorted({0, code - 13, code, 39 - code, 39})]
    cases = []
    for (a, b), profile in product(shorter + longer, range(4)):
        fixture = (a, b, profile)
        if name == "unrank":
            _, ways, _ = solve(a, b, profile)
            cases.extend((*fixture, rank) for rank in sorted({0, len(ways) - 1, len(ways), len(ways) // 2}))
        else:
            cases.append(fixture)
    for axis, invalid in enumerate(((I64_MIN, -1, 40, I64_MAX),
                                    (I64_MIN, -1, 40, I64_MAX),
                                    (I64_MIN, -1, 4, I64_MAX))):
        for value in invalid:
            row = [1, 2, 1, 0] if name == "unrank" else [1, 2, 1]
            row[axis] = value
            cases.append(tuple(row))
    if name == "unrank":
        cases.extend((1, 2, 1, rank) for rank in (I64_MIN, -1, I64_MAX))
    return list(dict.fromkeys(cases))


def harness(name, args, index):
    require(accepts(name, args) and type(index) is int and 0 <= index < LIMIT,
            "unsafe alignment probe")
    arguments = ", ".join(map(str, args))
    label, binding = f"{PREFIX}{index}", f"answer_{index}"
    return (f"bind {binding} = edit_{name}({arguments});\n"
            f'match on {binding} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", v); }} }}\n')


def records(root=DIRECTORY):
    return load_manifest(root, FORMAT, accepts, expected, MUTANTS)


def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS,
                         harness, PREFIX, LIMIT, "edit-alignment",
                         "scarp-edit-alignment-native-evidence/v1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args()
    evidence = verify(options.archive)
    content = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with options.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, report in evidence["tasks"].items():
        print(f"{name}: {report['explicit']['cases']} explicit, {report['generated']['cases']} generated, "
              f"{len(report['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")


if __name__ == "__main__":
    main()
