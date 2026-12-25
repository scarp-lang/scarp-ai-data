"""Verify exact hulls and canonical spans by exhaustive candidates."""
from itertools import combinations, permutations, product
from math import gcd, prod
from random import Random

from check_individual_lookup import integer, require

HULL = "exact-convex-hull-measure"
PRODUCT = "exact-maximum-product-span"
GCDSPAN = "shortest-exact-gcd-span"
TASKS = {HULL: 14, PRODUCT: 14, GCDSPAN: 14}
PROPERTY_CHUNK_SIZE = {HULL: 6, PRODUCT: 12, GCDSPAN: 10}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1


def inputs(slug, args):
    fields = {HULL: {"points"}, PRODUCT: {"values"}, GCDSPAN: {"values", "target"}}[slug]
    require(type(args) is dict and set(args) == fields, "exact-witness argument fields")
    if slug == HULL:
        points = args["points"]
        require(type(points) is list and len(points) <= 12, "point count")
        require(all(type(point) is list and len(point) == 2 for point in points), "point arity")
        return (tuple(tuple(map(integer, p)) for p in points),)
    values = args["values"]
    require(type(values) is list and len(values) <= 16, "span input size")
    row = tuple(map(integer, values))
    return (row,) if slug == PRODUCT else (row, integer(args["target"]))


def orientation(a, b, c):
    return (b[0]-a[0]) * (c[1]-a[1]) - (b[1]-a[1]) * (c[0]-a[0])


def hull_oracle(points):
    # Discover directed support edges without sorting or chain construction.
    unique = tuple(set(points))
    if len(unique) < 2:
        return f"{len(unique)} 0\n"
    vertices = set()
    doubled = 0
    for p, q in permutations(unique, 2):
        supports = True
        for r in unique:
            turn = orientation(p, q, r)
            between_endpoints = all(min(p[i],q[i]) <= r[i] <= max(p[i],q[i]) for i in range(2))
            if turn < 0 or (turn == 0 and not between_endpoints):
                supports = False
                break
        if supports:
            vertices.update((p, q))
            doubled += p[0] * q[1] - p[1] * q[0]
    return f"{len(vertices)} {doubled}\n"


def product_oracle(values):
    if not values:
        return "none\n"
    candidates = ((-prod(values[i:j]), i, j)
                  for i, j in combinations(range(len(values)+1), 2))
    negative_score, i, j = min(candidates)
    return f"some {-negative_score} {i} {j}\n"


def gcd_oracle(values, target):
    if target < 0:
        return "error target\n"
    # Compare every half-open span, without retaining a frontier of equivalent GCDs.
    candidates = ((j-i, i, j) for i, j in combinations(range(len(values)+1),2)
                  if gcd(*values[i:j]) == target)
    best = min(candidates, default=None)
    return "none\n" if best is None else f"some {best[1]} {best[2]}\n"


ORACLES = {HULL: hull_oracle, PRODUCT: product_oracle, GCDSPAN: gcd_oracle}


def expected_output(slug, args):
    return ORACLES[slug](*inputs(slug,args))


def render_harness(slug, args):
    values, *rest = inputs(slug,args)
    if slug == HULL:
        terms = [f"({x}, {y})" for x,y in values]
        element = "tuple<integer, integer>"
    else:
        terms = list(map(str,values))
        element = "integer"
    literal = "[list: " + (", ".join(terms) if terms else f"<{element}>") + "]"
    prefix = f"bind original = {literal};\n"
    check = f"assert(original == {literal});\n"
    if slug == HULL:
        return prefix + "bind outcome = exact_hull_measure(original);\n" + check + "print(outcome[0], outcome[1]);\n"
    if slug == PRODUCT:
        return (prefix + "bind outcome = exact_maximum_product_span(original);\n" + check
                + 'match on outcome { case None { print("none"); } '
                  'case Some(v) { print("some", v[0], v[1], v[2]); } }\n')
    return (prefix + f"bind outcome = shortest_gcd_span(original, {rest[0]});\n" + check
            + 'match on outcome { case Err(e) { print("error", e); } case Ok(answer) { '
              'match on answer { case None { print("none"); } '
              'case Some(v) { print("some", v[0], v[1]); } } } }\n')


def hull_args(points):
    return {"points": [list(map(str, p)) for p in points]}


def product_args(row):
    return {"values": list(map(str,row))}


def gcd_args(row, target):
    return {**product_args(row), "target": str(target)}


def domains(slug):
    if slug == HULL:
        grid = tuple(product((-1,0,1),repeat=2))
        for n in range(10):
            for row in combinations(grid,n):
                yield hull_args(reversed(row) if n % 2 else row)
        for n in range(1,5):
            yield hull_args([(MAXIMUM,MAXIMUM)]*n)
            yield hull_args([(MINIMUM,MAXIMUM),(MAXIMUM,MINIMUM),(MINIMUM,MINIMUM),(MAXIMUM,MAXIMUM)]*min(n,3))
        rng = Random(123420)
        for size in (3,6,8,12):
            for _ in range(16):
                yield hull_args((rng.randint(-8,8),rng.randint(-8,8)) for _ in range(size))
    elif slug == PRODUCT:
        for n in range(6):
            for row in product((-2,0,1),repeat=n):
                yield product_args(row)
        for n in range(1,17):
            for row in ([MINIMUM]*n, [MAXIMUM]*n, ([MINIMUM,0,MAXIMUM,-1]*4)[:n]):
                yield product_args(row)
    elif slug == GCDSPAN:
        for n in range(5):
            for row in product((-6,0,10),repeat=n):
                for target in (0,2,5,6,10):
                    yield gcd_args(row,target)
        rows = ([MINIMUM,MAXIMUM], [MINIMUM,0,-4]*5, [47,0]*8, list(range(-8,8)), [-6,-15,10,30,21])
        for row in rows:
            for target in (-1,0,1,2,4,6,47,MAXIMUM):
                yield gcd_args(row,target)
    else:
        raise ValueError(slug)


MUTANTS = {
    HULL: [
        ("retain_collinear_edge_points", "collinear", "> zero { break; }", ">= zero { break; }"),
        ("omit_upper_area", "shifted_rectangle", "hull_chain_area(lower) + hull_chain_area(upper)",
         "hull_chain_area(lower)"),
        ("double_count_endpoints", "line_two_vertices", "list_len(lower) + list_len(upper) - 2",
         "list_len(lower) + list_len(upper)"),
    ],
    PRODUCT: [
        ("forget_negative_extremum", "two_negatives_keep_minimum", "bind through_min = minimum * x;",
         "bind through_min = maximum * x;"),
        ("prefer_longer_equal_product", "same_start_prefer_end", "if maximum > best or", "if maximum >= best or"),
        ("exclude_last_endpoint", "positive_singleton", "var best_end = 1;", "var best_end = 0;"),
    ],
    GCDSPAN: [
        ("ignore_abs_on_singleton", "negative_single", "bind single = bigint_gcd(zero, value);",
         "bind single = value;"),
        ("prefer_later_tie", "equal_length_earliest", "length == best_length and start < best_start",
         "length == best_length and start > best_start"),
        ("keep_earliest_equivalent_suffix", "dedup_keep_short", "next = list_push(next, (common, pair[1]));\n            }",
         "next = list_push(next, (common, pair[1]));\n            } else {\n"
         "                next = list_set(next, list_len(next)-1, (common, pair[1]));\n            }"),
    ],
}
