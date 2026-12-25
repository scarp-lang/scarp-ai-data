"""Independent finite qualification for three sequence algorithms.

References use rank counting, a stack, and suffix DP. The oracles deliberately
instead enumerate pairs, join height-level components, and intersect windows.
"""
from itertools import combinations, combinations_with_replacement, product

from check_individual_lookup import integer, require

PAIR = "kth-exact-pair-distance"
HISTOGRAM = "largest-histogram-rectangle"
COMMON = "longest-common-contiguous-run"
TASKS = {PAIR: 14, HISTOGRAM: 14, COMMON: 14}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1
LIMIT = 20


def sequence(values):
    require(type(values) is list and len(values) <= LIMIT,
            "sequence algorithm requires at most twenty items")
    return tuple(map(integer, values))


def inputs(slug, arguments):
    keys = {PAIR: {"values", "rank"}, HISTOGRAM: {"heights"}, COMMON: {"left", "right"}}
    require(type(arguments) is dict and set(arguments) == keys[slug],
            f"{slug}: unexpected argument fields")
    if slug == PAIR:
        return sequence(arguments["values"]), integer(arguments["rank"])
    if slug == HISTOGRAM:
        return (sequence(arguments["heights"]),)
    return sequence(arguments["left"]), sequence(arguments["right"])


def pair_oracle(values, rank):
    size = len(values)
    if not 1 <= rank <= size * (size - 1) // 2:
        return "error rank\n"
    if tuple(sorted(values)) != values:
        return "error order\n"
    distances = sorted(b - a for a, b in combinations(values, 2))
    return f"ok {distances[rank - 1]}\n"


def histogram_oracle(heights):
    if any(height < 0 for height in heights):
        return "error negative\n"
    best = (0, 0, 0)
    # At each positive height, only maximal connected components can
    # maximize area: including any adjacent qualifying bar increases it.
    for level in sorted(set(heights) - {0}):
        occupied = [i for i, height in enumerate(heights) if height >= level]
        start = end = occupied[0]
        for i in (*occupied[1:], len(heights) + 1):
            if i == end + 1:
                end = i
                continue
            best = min(best, (-(end + 1 - start) * level, start, end + 1))
            start = end = i
    return f"ok {-best[0]} {best[1]} {best[2]}\n"


def common_oracle(left, right):
    # Exact immutable tuples avoid any claim about collision-prone hashes.
    # Enumerate lengths in reverse so the first hit has maximum length.
    for length in range(min(len(left), len(right)), 0, -1):
        right_starts = {}
        for j in range(len(right) - length + 1):
            right_starts.setdefault(right[j:j + length], j)
        for i in range(len(left) - length + 1):
            match = right_starts.get(left[i:i + length])
            if match is not None:
                return f"{length} {i} {match}\n"
    return "0 0 0\n"


def expected_output(slug, arguments):
    return {PAIR: pair_oracle, HISTOGRAM: histogram_oracle, COMMON: common_oracle}[slug](
        *inputs(slug, arguments)
    )


def list_literal(values):
    return "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"


def render_harness(slug, arguments):
    values = inputs(slug, arguments)
    first = list_literal(values[0])
    body = f"bind original = {first};\n"
    if slug == PAIR:
        body += f"bind outcome = kth_pair_distance(original, {values[1]});\n"
        printer = 'case Ok(v) { print("ok", v); }'
    elif slug == HISTOGRAM:
        body += "bind outcome = tallest_rectangle(original);\n"
        printer = 'case Ok(v) { print("ok", v[0], v[1], v[2]); }'
    else:
        second = list_literal(values[1])
        body += (f"bind other = {second};\n"
                 "bind answer = longest_common_run(original, other);\n"
                 f"assert(other == {second});\n"
                 f"assert(original == {first});\n"
                 "print(answer[0], answer[1], answer[2]);\n")
        return body
    return (body + f"assert(original == {first});\n"
            'match on outcome { case Err(e) { print("error", e); } '
            + printer + " }\n")


def pair_args(values, rank):
    return {"values": list(map(str, values)), "rank": str(rank)}


def histogram_args(heights):
    return {"heights": list(map(str, heights))}


def common_args(left, right):
    return {"left": list(map(str, left)), "right": list(map(str, right))}


def domains(slug):
    if slug == PAIR:
        for size in range(5):
            for values in combinations_with_replacement((-3, -1, 0, 2), size):
                for rank in range(0, size * (size - 1) // 2 + 2):
                    yield pair_args(values, rank)
        for values in ((MINIMUM, 1), (-1, MAXIMUM), (MINIMUM, MINIMUM + 1, MAXIMUM - 1),
                       (MINIMUM, -1, 0), (MINIMUM, MAXIMUM, MAXIMUM)):
            for rank in range(1, len(values) * (len(values) - 1) // 2 + 1):
                yield pair_args(values, rank)
        for values in ((3, -2), (1, 0, 1), (MAXIMUM, MINIMUM)):
            yield pair_args(values, 1)
            yield pair_args(values, MAXIMUM)
    elif slug == HISTOGRAM:
        for size in range(5):
            for heights in product((0, 1, 2, 4), repeat=size):
                yield histogram_args(heights)
        for heights in ((0, -1, 0), (-1, 4), (MAXIMUM, 1, MAXIMUM),
                        (MAXIMUM, MAXIMUM, MAXIMUM, 0), tuple(range(LIMIT)),
                        tuple(reversed(range(LIMIT))), (MAXIMUM,) * LIMIT):
            yield histogram_args(heights)
    elif slug == COMMON:
        values = tuple(x for length in range(4) for x in product((-1, 2), repeat=length))
        for left, right in product(values, repeat=2):
            yield common_args(left, right)
        for left, right in (((MINIMUM, MAXIMUM), (MAXIMUM, MINIMUM)),
                            ((1, 2) * 10, (2, 1) * 10),
                            ((0,) * LIMIT, (0,) * LIMIT),
                            ((MINIMUM,) * LIMIT, (MAXIMUM,) * LIMIT),
                            ((9, 7, 6, 8, 4), (5, 7, 6, 8, 3))):
            yield common_args(left, right)
    else:
        raise ValueError(slug)


TIE = "(begin_left < best_left or (begin_left == best_left and begin_right < best_right))"
MUTANTS = {
    PAIR: [
        ("strict_count", "rank_first_interior", ">= rank {", "> rank {"),
        ("ignore_first_right", "first_of_three", "var right = 1;", "var right = 2;"),
        ("deny_last_rank", "rank_last", "rank > size * (size - 1) / 2",
         "rank >= size * (size - 1) / 2"),
    ],
    HISTOGRAM: [
        ("inclusive_width", "single", "bigint_from_integer(right - left)",
         "bigint_from_integer(right - left + 1)"),
        ("prefer_later_start", "tied_starts", "left < best_left", "left > best_left"),
        ("permit_negative_one", "negative", "if height < 0", "if height < -1"),
    ],
    COMMON: [
        ("compare_order_not_equality", "no_match_ordered", "left[i] == right[j]", "left[i] <= right[j]"),
        ("reset_suffix_length", "middle_overlap", "length = previous[j] + 1;", "length = 1;"),
        ("prefer_later_left", "tie_left", TIE,
         "(begin_left > best_left or (begin_left == best_left and begin_right < best_right))"),
    ],
}
