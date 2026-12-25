"""Verify exact four-party apportionment and divisor-method certificates."""
import argparse
from fractions import Fraction
from functools import lru_cache
from itertools import product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "apportionment-alpha1"
PREFIX = "scarp-apportionment-"
LIMIT = 20
PARTIES = tuple(range(4))
ALLOCATION = {"hamilton", "dhondt", "sainte_lague"}
NAMES = ALLOCATION | {"audit"}
MUTANTS = {
    "hamilton": [
        ("reverse_remainder_tie", "tied_remainders",
         "remainder[party] > remainder[winner]", "remainder[party] >= remainder[winner]"),
        ("repeats_remainder_winner", "three_remainders",
         "remainder = array_set(remainder, winner, -1);", "remainder = array_set(remainder, winner, remainder[winner]);"),
    ],
    "dhondt": [
        ("uses_odd_divisors", "different_from_sainte_lague",
         "allocate_divisor(votes, house, 0)", "allocate_divisor(votes, house, 1)"),
        ("breaks_tie_toward_later_party", "four_way_tie",
         "left < right", "left > right"),
    ],
    "sainte_lague": [
        ("uses_consecutive_divisors", "different_from_dhondt",
         "allocate_divisor(votes, house, 1)", "allocate_divisor(votes, house, 0)"),
        ("breaks_tie_toward_later_party", "four_way_tie",
         "left < right", "left > right"),
    ],
    "audit": [
        ("ignores_total_mismatch", "wrong_house_total",
         "if sum != house", "if sum < 0"),
        ("audits_only_awarded_challengers", "misses_unawarded_challenger",
         "if priority_ahead(votes, challenger, next, party, last)",
         "if offered[challenger] > 0 and priority_ahead(votes, challenger, next, party, last)"),
    ],
}

def array_argument(value):
    return type(value) in (list, tuple) and len(value) == 4 and all(i64(n) for n in value)

def safe_arguments(name, args):
    if name not in NAMES or type(args) not in (list, tuple):
        return False
    if len(args) != (4 if name == "audit" else 2):
        return False
    return array_argument(args[0]) and i64(args[1]) and (
        name != "audit" or i64(args[2]) and array_argument(args[3])
    )

@lru_cache(maxsize=4096)
def priority_pool(weights, method):
    # Generate every possible award first, and globally sort rationals using
    # Fraction. This is not sequential greedy allocation or pairwise audit.
    marks = [
        (-Fraction(weight, seat if method == 0 else 2 * seat - 1), party, seat)
        for party, weight in enumerate(weights)
        for seat in range(1, 25)
    ]
    return tuple(party for _, party, _ in sorted(marks))

def divisor_result(weights, seats, method):
    chosen = priority_pool(weights, method)[:seats]
    return tuple(chosen.count(party) for party in PARTIES)

def hamilton_result(weights, seats):
    quotas = tuple(Fraction(weight * seats, sum(weights)) for weight in weights)
    integer_parts = tuple(int(quota) for quota in quotas)
    ranked = sorted(PARTIES, key=lambda party: (integer_parts[party] - quotas[party], party))
    bonuses = set(ranked[:seats - sum(integer_parts)])
    return tuple(part + (party in bonuses) for party, part in enumerate(integer_parts))

def oracle(name, args):
    require(safe_arguments(name, args), f"{name}: invalid harness arguments")
    weights, house, *remaining = args
    if not 0 <= house <= 24 or not all(0 <= weight <= 1000 for weight in weights) or sum(weights) == 0:
        return None
    if name == "hamilton":
        return hamilton_result(tuple(weights), house)
    if name != "audit":
        return divisor_result(tuple(weights), house, int(name == "sainte_lague"))
    method, offered = remaining
    if method not in (0, 1):
        return None
    return tuple(offered) == divisor_result(tuple(weights), house, method)

def expected(name, args):
    result = oracle(name, args)
    if result is None:
        return "none"
    if type(result) is bool:
        return "some " + str(result).lower()
    return "some " + " ".join(map(str, result))

def malformed_claims():
    for bad in (I64_MIN, -1, 1001, I64_MAX):
        for slot in PARTIES:
            yield tuple(bad if slot == position else 2 for position in PARTIES), 10
    for invalid_house in (I64_MIN, -1, 25, I64_MAX):
        yield (1, 0, 3, 0), invalid_house
    yield (0, 0, 0, 0), 8

def candidates(name):
    rows = []
    for votes in product(range(5), repeat=4):
        if not any(votes):
            continue
        houses = (0, 1, 2, 3, 7, 12, 24) if name != "audit" else (0, 1, 3, 24)
        for house in houses:
            if name != "audit":
                rows.append((votes, house))
                continue
            for method in (0, 1):
                good = divisor_result(votes, house, method)
                rows.append((votes, house, method, good))
                # Offer a different sum-preserving allocation (when possible)
                # and an otherwise correct certificate with the wrong total.
                if house:
                    giver = next(i for i in PARTIES if good[i])
                    receiver = (giver + 1) % 4
                    displaced = tuple(k - (i == giver) + (i == receiver) for i, k in enumerate(good))
                    rows.append((votes, house, method, displaced))
                rows.append((votes, house, method, (good[0] + 1, *good[1:])))
    for votes, house in malformed_claims():
        rows.append((votes, house, 0, (0, 0, 0, 0)) if name == "audit" else (votes, house))
    extremes = ((1000, 0, 999, 1), (1000, 1000, 1000, 1000), (0, 999, 1000, 1000))
    for votes, house in product(extremes, range(25)):
        if name == "audit":
            for method in (0, 1):
                rows.append((votes, house, method, divisor_result(votes, house, method)))
        else:
            rows.append((votes, house))
    if name == "audit":
        rows.extend(((1, 1, 1, 1), 1, method, (1, 0, 0, 0)) for method in (-1, 2, I64_MAX))
        rows.extend(((1, 1, 1, 1), 1, 0, (value, 0, 0, 0)) for value in (I64_MIN, -1, 3, I64_MAX))
    return rows

def array_source(values):
    return "[array: " + ",".join(map(str, values)) + "]"

def harness(name, args, i):
    require(safe_arguments(name, args), f"{name}: invalid harness arguments")
    votes, house, *rest = args
    run = f"{array_source(votes)}, {house}"
    if name == "audit":
        method, offered = rest
        run += f", {method}, {array_source(offered)}"
    bind = f"bind result_{i} = seat_{name}({run});\n"
    label = f"{PREFIX}{i}"
    fields = "value" if name == "audit" else "value[0], value[1], value[2], value[3]"
    return (bind + f'match on result_{i} {{ case None {{ print("{label} none"); }} '
            f'case Some(value) {{ print("{label} some", {fields}); }} }}\n')

def records(root=DIRECTORY):
    return load_manifest(root, "scarp-research-apportionment/v1", safe_arguments, expected, MUTANTS)

def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness, PREFIX, LIMIT,
                         "apportionment", "scarp-apportionment-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    evidence = verify(args.archive)
    content = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(content)
    for name, member in evidence["tasks"].items():
        print(f"{name}: {member['explicit']['cases']} explicit, {member['generated']['cases']} generated, "
              f"{len(member['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
