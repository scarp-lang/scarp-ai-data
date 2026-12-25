"""Verify stable ordinal-preference matchings on the published Scarp compiler."""
import argparse
from functools import lru_cache
from itertools import permutations, product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "stable-preferences-alpha1"
FORMAT = "scarp-research-stable-preferences/v1"
PREFIX = "scarp-stable-preferences-"
LIMIT = 24
PERMUTATIONS = tuple(permutations(range(3)))
ARITY = {"left": 2, "right": 2, "audit": 3, "count": 2}
MUTANTS = {
    "left": (
        ("takes_receiver_optimum", "distinct_optima",
         "bind assignment = stable_propose(left, right);",
         "bind assignment = stable_inverse(stable_propose(right, left));"),
        ("inverts_left_to_right_result", "left_three_cycle",
         "Some(stable_encode(assignment));",
         "Some(stable_encode(stable_inverse(assignment)));"),
    ),
    "right": (
        ("takes_proposer_optimum", "distinct_optima",
         "bind assignment = stable_propose(right, left);",
         "bind assignment = stable_inverse(stable_propose(left, right));"),
        ("omits_right_to_left_inversion", "right_three_cycle",
         "Some(stable_encode(stable_inverse(assignment)));",
         "Some(stable_encode(assignment));"),
    ),
    "audit": (
        ("counts_one_sided_interest", "one_sided_interest",
         "stable_rank(left_row, target) < current and stable_rank(right_row, person) < stable_rank(right_row, inverse[target])",
         "stable_rank(left_row, target) < current or stable_rank(right_row, person) < stable_rank(right_row, inverse[target])"),
        ("transposes_blocker_mask", "asymmetric_blocker_mask",
         "person * 3 + target", "target * 3 + person"),
    ),
    "count": (
        ("omits_last_permutation", "last_is_stable",
         "while code < 6 {", "while code < 5 {"),
        ("counts_unstable_permutations", "unique",
         "stable_blockers(left, right, assignment) == 0",
         "stable_blockers(left, right, assignment) != 0"),
    ),
}


def accepts(name, args):
    return (name in ARITY and type(args) in (list, tuple)
            and len(args) == ARITY[name] and all(i64(value) for value in args))


def rankings(code):
    return tuple(PERMUTATIONS[(code // base) % 6] for base in (1, 6, 36))


def encode(assignment):
    a, b, c = assignment
    return 9 * a + 3 * b + c


def invert(assignment):
    return tuple(assignment.index(target) for target in range(3))


def desirable_edges(ranks, assigned):
    """Return each person’s partners strictly preferred to their assigned one."""
    return {(person, candidate) for person, order in enumerate(ranks)
            for candidate in order[:order.index(assigned[person])]}


def preferred_mutually(left, right, given):
    """Blocking pairs are an intersection, not a trace of proposals or rank comparisons."""
    wants_left = desirable_edges(left, given)
    wants_right = desirable_edges(right, invert(given))
    return wants_left & {(person, target) for target, person in wants_right}


@lru_cache(maxsize=8192)
def stable_matchings(left_code, right_code):
    left, right = rankings(left_code), rankings(right_code)
    return tuple(given for given in PERMUTATIONS if not preferred_mutually(left, right, given))


def score(assignment, preference):
    return tuple(row.index(partner) for row, partner in zip(preference, assignment))


def oracle(name, args):
    require(accepts(name, args), "unsafe preference arguments")
    left_code, right_code = args[:2]
    if not (0 <= left_code < 216 and 0 <= right_code < 216):
        return None
    left, right = rankings(left_code), rankings(right_code)
    if name == "audit":
        by_code = {encode(p): p for p in PERMUTATIONS}
        given = by_code.get(args[2])
        if given is None:
            return None
        return sum(1 << (3 * person + target)
                   for person, target in preferred_mutually(left, right, given))
    admissible = stable_matchings(left_code, right_code)
    if name == "count":
        return len(admissible)
    if name == "left":
        return encode(min(admissible, key=lambda given: score(given, left)))
    return encode(min(admissible, key=lambda given: score(invert(given), right)))


def expected(name, args):
    value = oracle(name, args)
    return "none" if value is None else f"some {value}"


def pairs():
    fixed = (0, 1, 35, 173, 215)
    sparse = [(a, b) for a, b in product(range(216), fixed)]
    sparse += [(b, a) for a, b in sparse]
    rng = Random(0x5A8B1E)
    sparse += [(rng.randrange(216), rng.randrange(216)) for _ in range(256)]
    return list(dict.fromkeys(sparse))


def candidates(name):
    profiles = pairs()
    invalid = (I64_MIN, -1, 216, I64_MAX)
    pairs_with_invalid = [*((v, 80) for v in invalid), *((80, v) for v in invalid)]
    if name != "audit":
        return profiles + pairs_with_invalid
    codes = tuple(encode(assignment) for assignment in PERMUTATIONS)
    result = [(*pair, code) for pair in profiles[::5] for code in codes]
    result += [(*pair, 5) for pair in pairs_with_invalid]
    result += [(0, 0, bad) for bad in (I64_MIN, -1, 0, 1, 3, 4, 24, 26, 27, I64_MAX)]
    return result


def harness(name, args, index):
    require(accepts(name, args) and type(index) is int and 0 <= index < LIMIT,
            "unsafe stable matching probe")
    arguments = ", ".join(map(str, args))
    label, binding = f"{PREFIX}{index}", f"answer_{index}"
    return (f"bind {binding} = preferences_{name}({arguments});\n"
            f'match on {binding} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", v); }} }}\n')


def records(root=DIRECTORY):
    return load_manifest(root, FORMAT, accepts, expected, MUTANTS)


def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS,
                         harness, PREFIX, LIMIT, "stable-preferences",
                         "scarp-stable-preferences-native-evidence/v1")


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
