"""Independent permutation, cut-set and periodic oracles for exact algorithms."""
from itertools import combinations, permutations, product
from math import gcd, prod
from random import Random

from check_individual_lookup import integer, require

DET = "exact-square-determinant"
PART = "exact-contiguous-partition"
FLOOR = "exact-affine-floor-sum"
TASKS = {DET: 14, PART: 14, FLOOR: 14}
PROPERTY_CHUNK_SIZE = {DET: 8, PART: 2, FLOOR: 8}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1


def integers(raw, maximum):
    require(type(raw) is list and len(raw) <= maximum, "optimization input length")
    return tuple(map(integer, raw))


def inputs(slug, args):
    expected = {
        DET: {"size", "cells"}, PART: {"values", "groups"},
        FLOOR: {"count", "slope", "offset", "modulus"},
    }[slug]
    require(type(args) is dict and set(args) == expected, "optimization argument fields")
    if slug == DET:
        return integer(args["size"]), integers(args["cells"], 28)
    if slug == PART:
        return integers(args["values"], 12), integer(args["groups"])
    return tuple(integer(args[k]) for k in ("count", "slope", "offset", "modulus"))


def determinant_oracle(n, cells):
    if not 0 <= n <= 5:
        return "error size\n"
    if len(cells) != n*n:
        return "error cells\n"
    # Leibniz expansion: no pivot selection or divisions.
    total = 0
    for permutation in permutations(range(n)):
        inversion_count = sum(permutation[i] > permutation[j] for i, j in combinations(range(n), 2))
        term = prod(cells[row*n + column] for row, column in enumerate(permutation))
        total += term if inversion_count % 2 == 0 else -term
    return f"ok {total}\n"


def partition_oracle(values, groups):
    if not values and groups == 0:
        return "ok 0\n"
    if not 1 <= groups <= len(values):
        return "error groups\n"
    if any(weight < 0 for weight in values):
        return "error weight\n"
    # Enumerate every legal cut set, independently of greedy feasibility.
    best = None
    for cuts in combinations(range(1, len(values)), groups - 1):
        boundaries = (0, *cuts, len(values))
        load = max(sum(values[l:r]) for l, r in zip(boundaries, boundaries[1:]))
        best = load if best is None else min(best, load)
    return f"ok {best}\n"


def periodic_floor_oracle(count, slope, shift, modulus):
    if count < 0:
        return "error count\n"
    if not 1 <= modulus <= 256:
        return "error modulus\n"
    # A period of residues advances every quotient by the same exact
    # drift; the compiler reference instead transposes lattice counts.
    period = modulus // gcd(slope, modulus)
    drift = slope * period // modulus
    whole, tail = divmod(count, period)
    phase = [(slope * index + shift) // modulus for index in range(period)]
    total = (whole * sum(phase) + period * drift * whole * (whole - 1) // 2
             + sum(phase[:tail]) + tail * whole * drift)
    return f"ok {total}\n"


ORACLES = {DET: determinant_oracle, PART: partition_oracle, FLOOR: periodic_floor_oracle}


def expected_output(slug, args):
    return ORACLES[slug](*inputs(slug, args))


def literal(values):
    return "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"


def render_harness(slug, args):
    values = inputs(slug, args)
    checks = ""
    if slug == DET:
        size, cells = values
        text = literal(cells)
        before = f"bind original = {text};\n"
        call = f"exact_square_determinant({size}, original)"
        checks = f"assert(original == {text});\n"
    elif slug == PART:
        row, groups = values
        text = literal(row)
        before = f"bind original = {text};\n"
        call = f"exact_partition_capacity(original, {groups})"
        checks = f"assert(original == {text});\n"
    else:
        before = ""
        call = "exact_affine_floor_sum(" + ", ".join(map(str, values)) + ")"
    return (before + f"bind outcome = {call};\n" + checks
            + 'match on outcome { case Err(e) { print("error", e); } '
              'case Ok(v) { print("ok", v); } }\n')


def det_args(n, cells):
    return {"size": str(n), "cells": list(map(str, cells))}


def part_args(values, groups):
    return {"values": list(map(str, values)), "groups": str(groups)}


def floor_args(n, a, b, m):
    return {k: str(v) for k, v in zip(("count", "slope", "offset", "modulus"), (n, a, b, m), strict=True)}


def domains(slug):
    if slug == DET:
        yield det_args(0, [])
        for v in (MINIMUM, -1, 0, 1, MAXIMUM):
            yield det_args(1, [v])
        for row in product((-2, 0, 3), repeat=4):
            yield det_args(2, row)
        rng = Random(60803)
        for n, runs in ((3, 120), (4, 32), (5, 16)):
            for _ in range(runs):
                yield det_args(n, [rng.randint(-9, 9) for _ in range(n*n)])
        for n in range(2, 6):
            yield det_args(n, [MAXIMUM if j == i else 0 for i in range(n) for j in range(n)])
            yield det_args(n, [MINIMUM if j == (i+1) % n else 0 for i in range(n) for j in range(n)])
        for n, row in ((-1, []), (6, []), (3, [1]*8), (2, [0]*5)):
            yield det_args(n, row)
    elif slug == PART:
        for n in range(5):
            for row in product((0, 1, 4), repeat=n):
                for k in range(n+1):
                    yield part_args(row, k)
        for row in ([MAXIMUM]*12, [0, MAXIMUM]*6, [MAXIMUM, 0, 1]*4,
                    [9,1,9,1,9,1,1], [MINIMUM], [0, -1, MAXIMUM]):
            for k in range(1, len(row)+1):
                yield part_args(row, k)
    elif slug == FLOOR:
        for n, a, b, m in product((0, 1, 2, 7, 12), (-5, -2, 0, 3),
                                  (-8, -1, 0, 1, 9), (1, 2, 3, 7)):
            yield floor_args(n, a, b, m)
        for n, a, b, m in product((MAXIMUM, MAXIMUM - 1), (MINIMUM, -1, MAXIMUM),
                                  (MINIMUM, 0, MAXIMUM), (1, 64, 251, 256)):
            yield floor_args(n, a, b, m)
        for n, m in ((-1, 0), (-1, 7), (0, 0), (3, 257)):
            yield floor_args(n, 0, 0, m)
    else:
        raise ValueError(slug)


MUTANTS = {
    DET: [
        ("empty_zero", "empty_identity", "if size == 0 { return new result<bigint, string>::Ok(one); }",
         "if size == 0 { return new result<bigint, string>::Ok(zero); }"),
        ("ignore_swap_parity", "requires_swap", "sign = zero - sign;", "sign = sign;"),
        ("omit_previous_pivot", "triangular_three", "numerator / previous", "numerator / one"),
    ],
    PART: [
        ("split_on_exact_fit", "exact_fit", "if candidate > middle", "if candidate >= middle"),
        ("prefer_max_even_for_one_group", "wide_single_group", "upper = upper + value;",
         "upper = lower;"),
        ("lose_weight_on_split", "more_than_one_group", "running = value;", "running = zero;"),
    ],
    FLOOR: [
        ("truncate_negative_slope", "negative_slope", "qa = qa - one;", "qa = qa;"),
        ("truncate_negative_offset", "negative_offset", "qb = qb - one;", "qb = qb;"),
        ("include_count_endpoint", "empty_range", "var n = bigint_from_integer(count);",
         "var n = bigint_from_integer(count) + one;"),
    ],
}
