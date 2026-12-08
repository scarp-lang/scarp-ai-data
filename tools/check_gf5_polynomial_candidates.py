"""Qualify bounded GF(5) polynomial operations with a coefficient-list oracle."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "gf5-polynomials-alpha1"
ARITY = {"division": 2, "gcd": 2, "roots": 1, "inverse": 2}
PREFIX = "gf5-polynomial-"
MUTANTS = {
    "division": [
        ("forgets_modular_inverse", "nonmonic_divisor",
         "quotient += factor * shift;",
         "quotient += reduce5(factor * coeff(divisor, leading)) * shift;"),
        ("overwrites_previous_quotient_coefficients", "several_quotient_terms",
         "quotient += factor * shift;", "quotient = factor * shift;"),
    ],
    "gcd": [
        ("returns_nonmonic_associate", "same_nonmonic",
         "Some(scale(left, inv_scalar(coeff(left, peak(left)))))", "Some(left)"),
        ("uses_wrong_result_when_rhs_zero", "zero_rhs",
         "var left = a;\n    var right = b;\n    while right != 0 {",
         "var left = b;\n    var right = b;\n    while right != 0 {"),
    ],
    "roots": [
        ("loses_last_field_element", "root_four", "while x < 5 {", "while x < 4 {"),
        ("equates_simple_and_repeated", "mix_simple_repeated",
         "at_point(derivative, x) == 0", "at_point(derivative, x) >= 0"),
    ],
    "inverse": [
        ("forgets_gcd_normalization", "constant_nonunit_scalar",
         "Some(scale(x, inv_scalar(left)))", "Some(x)"),
        ("adds_bezout_product", "negative_bezout_coefficient",
         "add_scaled(x, mul_poly(division[0], y), -1)",
         "add_scaled(x, mul_poly(division[0], y), 1)"),
    ],
}

def trimmed(values):
    while values and not values[-1]:
        values.pop()
    return tuple(values)

@lru_cache(maxsize=4096)
def digits(word):
    sequence = []
    while word:
        word, remainder = divmod(word, 5)
        sequence.append(remainder)
    return tuple(sequence)

def packed(values):
    return sum(v * 5 ** i for i, v in enumerate(values))

def modulo_convolve(a, b):
    sums = [0] * max(0, len(a) + len(b) - 1)
    for i, v in enumerate(a):
        for j, w in enumerate(b):
            sums[i + j] += v * w
    return trimmed([s % 5 for s in sums])

@lru_cache(maxsize=65536)
def divide(a, b):
    # Eliminate in a padded coefficient list with modular inverse supplied
    # by the host; there is no packed-word arithmetic or mutation in inputs.
    values = list(a)
    n = len(a) - len(b) + 1
    quotient = [0] * max(0, n)
    for i in reversed(range(n)):
        coefficient = values[i + len(b) - 1] * pow(b[-1], -1, 5) % 5
        quotient[i] = coefficient
        for j, value in enumerate(b):
            values[i + j] = (values[i + j] - coefficient * value) % 5
    return trimmed(quotient), trimmed(values)

def monic_words(length):
    for degree in reversed(range(length)):
        for suffix in range(5 ** degree):
            yield digits(5 ** degree + suffix)

def safe(name, args):
    return (name in ARITY and type(args) in (tuple, list) and len(args) == ARITY[name]
            and all(i64(v) for v in args))

def answer(name, args):
    require(safe(name, args), "unsafe polynomial arguments")
    if not all(0 <= v < 625 for v in args):
        return None
    a = digits(args[0])
    if name == "roots":
        roots = [0, 0]
        for point in range(5):
            factor = ((-point) % 5, 1)
            if not divide(a, factor)[1]:
                roots[0] |= 1 << point
                if not divide(a, modulo_convolve(factor, factor))[1]:
                    roots[1] |= 1 << point
        return tuple(roots)
    b = digits(args[1])
    if name == "division":
        return tuple(map(packed, divide(a, b))) if b else None
    if name == "gcd":
        if not (a or b):
            return (0,)
        length = min(len(a), len(b)) if a and b else max(len(a), len(b))
        # Enumerate common monic divisors, independently of Euclid.
        return next((packed(v),) for v in monic_words(length)
                    if not divide(a, v)[1] and not divide(b, v)[1])
    if len(b) <= 1:
        return None
    # Enumerate the unique inverse representative modulo b, if it exists.
    # A product is formed by convolution and tested by modular reduction.
    return next(((i,) for i in range(5 ** (len(b) - 1))
                 if divide(modulo_convolve(a, digits(i)), b)[1] == (1,)), None)

def expected(name, args):
    result = answer(name, args)
    return "none" if result is None else "some " + " ".join(map(str, result))

def candidates(name):
    invalid = (I64_MIN, -1, 625, I64_MAX)
    if name == "roots":
        return [(v,) for v in (*range(625), *invalid)]
    rng = Random(53845)
    ordered = list(product(range(25), repeat=2))
    ordered.extend((rng.randrange(625), rng.randrange(625)) for _ in range(260))
    ordered.extend((v, 0) for v in range(625) if v % 13 == 0)
    ordered.extend((v, v) for v in range(625) if v % 19 == 0)
    ordered.extend(pair for v in invalid for pair in ((v, 1), (1, v)))
    return list(dict.fromkeys(ordered))

def harness(name, args, i):
    require(safe(name, args), "unsafe polynomial candidate invocation")
    symbol = f"{PREFIX}{i}"
    params = ", ".join(map(str, args))
    fields = "v[0], v[1]" if name in {"division", "roots"} else "v"
    return (f"bind candidate_{i} = gf5_{name}({params});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, "scarp-research-gf5-polynomials/v1", safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         35, "gf5-polynomial", "scarp-gf5-polynomial-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.archive)
    content = json.dumps(report, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(content)
    for name, task in report["tasks"].items():
        print(f"{name}: {task['explicit']['cases']} explicit, {task['generated']['cases']} generated, "
              f"{len(task['behaviorally_rejected_mutants'])} rejected executable mutants")
    print("report sha256:", sha256(content.encode()))

if __name__ == "__main__":
    main()
