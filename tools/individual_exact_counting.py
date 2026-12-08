"""Qualification oracles for count-vector optimization and base-ten periods."""
from itertools import combinations_with_replacement, product
from math import gcd

from check_individual_lookup import integer, require

CHANGE = "canonical-minimum-coin-change"
DECIMAL = "exact-decimal-period-shape"
TASKS = {CHANGE: 14, DECIMAL: 14}
PROPERTY_CHUNK_SIZE = {DECIMAL: 2}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1
MAX_AMOUNT, MAX_COIN_TYPES, MAX_DENOMINATOR = 40, 8, 256


def inputs(slug, args):
    keys = {"coins", "amount"} if slug == CHANGE else {"numerator", "denominator"}
    require(type(args) is dict and set(args) == keys, "counting arguments")
    if slug == DECIMAL:
        return integer(args["numerator"]), integer(args["denominator"])
    require(type(args["coins"]) is list and len(args["coins"]) <= MAX_COIN_TYPES,
            "change denomination list length")
    return tuple(map(integer, args["coins"])), integer(args["amount"])


def count_vectors(coins, amount, index=0):
    """Enumerate multisets by count of each distinct denomination."""
    if amount == 0:
        yield ()
    elif index < len(coins):
        coin = coins[index]
        for copies in range(amount // coin + 1):
            for remainder in count_vectors(coins, amount - copies * coin, index + 1):
                yield (coin,) * copies + remainder


def change_oracle(coins, amount):
    if not 0 <= amount <= MAX_AMOUNT:
        return "error amount\n"
    if any(coin <= 0 for coin in coins):
        return "error coin\n"
    distinct = tuple(sorted({coin for coin in coins if coin <= amount}))
    best = min(count_vectors(distinct, amount), key=lambda values: (len(values), values), default=None)
    if best is None:
        return "none\n"
    return f"some {len(best)}\n" + "".join(f"{coin}\n" for coin in best)


def remove_factor(value, factor):
    exponent = 0
    while value % factor == 0:
        value //= factor
        exponent += 1
    return value, exponent


def decimal_oracle(numerator, denominator):
    if not 1 <= denominator <= MAX_DENOMINATOR:
        return "error denominator\n"
    # Reduce first, then separate the factors dividing base ten. Their
    # larger valuation is exactly the prefix length. The period of the
    # coprime remainder is the order of ten in its multiplicative group.
    reduced = denominator // gcd(numerator, denominator)
    reduced, twos = remove_factor(reduced, 2)
    reduced, fives = remove_factor(reduced, 5)
    period = 0
    if reduced > 1:
        period = next(exponent for exponent in range(1, reduced + 1)
                      if pow(10, exponent, reduced) == 1)
    return f"ok {max(twos, fives)} {period}\n"


def expected_output(slug, args):
    oracle = change_oracle if slug == CHANGE else decimal_oracle
    return oracle(*inputs(slug, args))


def render_harness(slug, args):
    if slug == CHANGE:
        coins, amount = inputs(slug, args)
        literal = "[list: " + (", ".join(map(str, coins)) if coins else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                f"bind outcome = canonical_minimum_change(original, {amount});\n"
                f"assert(original == {literal});\n"
                'match on outcome { case Err(e) { print("error", e); } '
                'case Ok(v) { match on v { case None { print("none"); } '
                'case Some(coins) { print("some", list_len(coins)); var i = 0; '
                'while i < list_len(coins) { print(coins[i]); i += 1; } } } } }\n')
    numerator, denominator = inputs(slug, args)
    return (f"bind outcome = decimal_period_shape({numerator}, {denominator});\n"
            'match on outcome { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v[0], v[1]); } }\n')


def change_args(coins, amount):
    return {"coins": list(map(str, coins)), "amount": str(amount)}


def decimal_args(numerator, denominator):
    return {"numerator": str(numerator), "denominator": str(denominator)}


def domains(slug):
    if slug == CHANGE:
        for length in range(4):
            for coins in combinations_with_replacement((1, 2, 4, 5), length):
                for amount in range(12):
                    yield change_args(coins, amount)
        for coins in ((5, 2, 4), (MAXIMUM, 1, 11), tuple(range(8, 0, -1)), (3, 1, 3, 4)):
            for amount in (0, 1, 6, 13, 29, 40):
                yield change_args(coins, amount)
        for coins, amount in (([1, 0], 0), ([MINIMUM], 15), ([0], -1), ([], 41), ([], MAXIMUM)):
            yield change_args(coins, amount)
    elif slug == DECIMAL:
        for numerator, denominator in product((MINIMUM, -7, -1, 0, 1, 2, 6, 11, MAXIMUM), range(1, 49)):
            yield decimal_args(numerator, denominator)
        for denominator in (64, 96, 97, 109, 125, 149, 193, 251, 253, 255, MAX_DENOMINATOR):
            for numerator in (MINIMUM, -1, 1, MAXIMUM):
                yield decimal_args(numerator, denominator)
        for invalid in (MINIMUM, -1, 0, 257, MAXIMUM):
            yield decimal_args(1, invalid)
    else:
        raise ValueError(slug)


MUTANTS = {
    CHANGE: [
        ("prefer_last_input_coin", "canonical_tie", "coin <= remaining and coin < selected and",
         "coin <= remaining and"),
        ("reject_denomination_one", "unit_coin", "if coins[i] <= 0", "if coins[i] <= 1"),
        ("reject_zero_amount", "zero_no_coins", "if amount < 0", "if amount <= 0"),
    ],
    DECIMAL: [
        ("force_zero_prefix", "mixed", "Ok((first, position - first))", "Ok((0, position - first))"),
        ("track_binary_period", "one_seventh", "remainder * 10 % denominator",
         "remainder * 2 % denominator"),
        ("deny_maximum_denominator", "maximum_denominator", "denominator > 256", "denominator >= 256"),
    ],
}
