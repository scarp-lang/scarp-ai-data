"""Exact arithmetic oracles using divisibility and allowed-prefix counting."""
from itertools import product

from check_individual_lookup import integer, require

GEOM = "exact-modular-geometric-sum"
BALLOT = "exact-credited-ballot-count"
TASKS = {GEOM: 14, BALLOT: 14}
PROPERTY_CHUNK_SIZE = {GEOM: 1, BALLOT: 8}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1
FIELDS = {GEOM: ("base","count","modulus"), BALLOT: ("up","down","credit")}


def inputs(slug,args):
    fields = FIELDS[slug]
    require(type(args) is dict and set(args) == set(fields), "combinatorics argument fields")
    return tuple(integer(args[k]) for k in fields)


def geometric_oracle(base, count, modulus):
    if count < 0:
        return "error count\n"
    if modulus <= 0:
        return "error modulus\n"
    if base == 1:
        return f"ok {count % modulus}\n"
    # Divide only after reduction modulo the product with the divisor.
    # This requires no modular inverse, even when base-1 shares factors with modulus.
    divisor = base-1
    reduced = pow(base,count,abs(divisor)*modulus)
    numerator = reduced-1
    require(numerator % divisor == 0, "geometric numerator not divisible")
    return f"ok {(numerator//divisor) % modulus}\n"


def ballot_oracle(up, down, credit):
    if not all(0 <= x <= 80 for x in (up,down,credit)):
        return "error bounds\n"
    # Count permitted paths on a prefix grid, not by reflection or binomial subtraction.
    states = [0]*(down+1)
    states[0] = 1
    for u in range(up+1):
        for d in range(down+1):
            if d > credit + u:
                states[d] = 0
            elif d:
                states[d] += states[d-1]
    return f"ok {states[-1]}\n"


ORACLES = {GEOM: geometric_oracle, BALLOT: ballot_oracle}
FUNCTIONS = {GEOM: "exact_modular_geometric_sum", BALLOT: "exact_credited_ballots"}


def args_for(slug,*args):
    return dict(zip(FIELDS[slug],map(str,args),strict=True))


def expected_output(slug,args):
    return ORACLES[slug](*inputs(slug,args))


def render_harness(slug,args):
    values = ", ".join(map(str,inputs(slug,args)))
    return (f"bind outcome = {FUNCTIONS[slug]}({values});\n"
            'match on outcome { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v); } }\n')


def domains(slug):
    if slug == GEOM:
        for data in product((-3,-2,-1,0,1,2,5),(0,1,2,3,7,13),(1,2,3,7,32,101)):
            yield args_for(slug,*data)
        # Full-length counts at modest moduli and separately wide moduli
        # at moderate counts, within the unchanged pinned compiler budget.
        for data in product((MINIMUM,MAXIMUM,-2,0,2),(MAXIMUM,MAXIMUM-1,2**31),(1,97,2**24+9)):
            yield args_for(slug,*data)
        for data in product((MINIMUM,MAXIMUM,-2),(63,4095,2**31),(2**40,MAXIMUM-8,MAXIMUM)):
            yield args_for(slug,*data)
        for data in ((4,-1,0),(4,0,0),(4,3,-1),(4,MINIMUM,MAXIMUM)):
            yield args_for(slug,*data)
    elif slug == BALLOT:
        for data in product(range(7),range(7),range(6)):
            yield args_for(slug,*data)
        for data in product((71,79,80),(71,79,80),(0,1,13,80)):
            yield args_for(slug,*data)
        for data in ((0,0,81),(-1,0,1),(0,81,1),(MAXIMUM,0,0), (0,0,MINIMUM)):
            yield args_for(slug,*data)
    else:
        raise ValueError(slug)


MUTANTS = {
    GEOM: [
        ("one_term_is_zero", "one_term", "var block_sum = one % m;", "var block_sum = zero;"),
        ("double_without_power", "four_terms", "block_sum + block_power * block_sum",
         "block_sum + block_sum"),
        ("append_without_offset", "three_terms", "sum + multiplier * block_sum", "sum + block_sum"),
    ],
    BALLOT: [
        ("reject_when_credit_covers", "credit_saves", "if credit + up < down", "if up < down"),
        ("reflection_off_by_one", "catalan_three", "down - credit - 1", "down - credit"),
        ("count_forbidden_prefixes", "catalan_three", "every - crossed", "every"),
    ],
}
