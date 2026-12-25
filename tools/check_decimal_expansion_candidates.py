"""Qualify exact signed decimal expansions against Fractions and remainder traces."""
import argparse
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "decimal-expansion-alpha1"
FORMAT = "scarp-research-decimal-expansion/v1"
PREFIX = "decimal-expansion-"
ARITIES = {"prefix": 3, "digit": 3, "round": 3, "cycle": 2}

MUTANTS = {
    "prefix": [
        ("always_returns_positive_prefix", "negative", "signed(n, scaled / d)", "scaled / d"),
        ("computes_unscaled_remainder", "changes_residual", "scaled % d", "magnitude(n) % d"),
    ],
    "digit": [
        ("reads_the_next_digit", "first", "var step = 1", "var step = 0"),
        ("retains_entire_integer_part", "mixed", "magnitude(n) % d", "magnitude(n)"),
    ],
    "round": [
        ("rounds_even_ties_away", "even_tie", "doubled == d and quotient % 2 == 1", "doubled == d"),
        ("truncates_positive_non_tie", "strict_up", "doubled > d or", "doubled < d or"),
    ],
    "cycle": [
        ("uses_unreduced_denominator", "fraction_reduces", "d / gcd(magnitude(n), d)", "d"),
        ("uses_sum_instead_of_max", "mixed_base_factors", "var transient = twos;\n    if fives > transient { transient = fives; }", "var transient = twos + fives;"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

def remainder_cycle(n, denominator):
    residue = abs(n) % denominator
    first = {}
    while residue and residue not in first:
        first[residue] = len(first)
        residue = (10 * residue) % denominator
    if not residue:
        return len(first), 0
    start = first[residue]
    return start, len(first) - start

def expected(name, args):
    require(safe(name, args), "unsafe invocation")
    n, d, *places = args
    if not -512 <= n <= 512 or not 1 <= d <= 64:
        return "none"
    if name == "cycle":
        transient, period = remainder_cycle(n, d)
        return f"some {transient} {period}"
    precision, = places
    if not (1 if name == "digit" else 0) <= precision <= 8:
        return "none"
    exact = Fraction(n, d) * 10 ** precision
    if name == "prefix":
        truncated = int(exact)
        residual = abs(exact - truncated) * d
        assert residual.denominator == 1
        return f"some {truncated} {residual}"
    if name == "digit":
        if precision == 1:
            return f"some {int(abs(exact)) % 10}"
        return f"some {int(abs(exact)) - 10 * int(abs(exact / 10))}"
    return f"some {round(exact)}"

def candidates(name):
    rng = Random(615104)
    numbers = (-512, -101, -64, -32, -10, -1, 0, 1, 2, 3, 5, 10, 64, 180, 511, 512)
    invalid = [(I64_MIN, 1), (I64_MAX, 1), (0, -1), (0, 0), (0, 65)]
    pairs = list(product(numbers, range(1, 65)))
    if name == "cycle":
        return pairs + invalid
    limited = [(n, d, rng.randrange(9)) for n, d in pairs]
    limited.extend((n, d, p) for n, d in product((-7, -5, -1, 1, 5, 7), (2, 4, 5, 7, 8))
                   for p in range(9))
    limited.extend((n, d, 1) for n, d in invalid)
    limited.extend((1, 1, p) for p in (I64_MIN, -1, 9, I64_MAX))
    return list(dict.fromkeys(limited))

def harness(name, args, i):
    require(safe(name, args), "unsafe decimal candidate")
    symbol = f"{PREFIX}{i}"
    params = ", ".join(map(str, args))
    fields = "v[0], v[1]" if name in {"prefix", "cycle"} else "v"
    return (f"bind candidate_{i} = decimal_{name}({params});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         38, "decimal-expansion", "scarp-decimal-expansion-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.archive)
    encoded = json.dumps(report, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(encoded)
    print("report sha256:", sha256(encoded.encode()))

if __name__ == "__main__":
    main()
