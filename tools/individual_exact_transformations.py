"""Graph search and combinatorial block enumeration as independent oracles."""
from collections import Counter
from heapq import heappop, heappush
from itertools import product
from math import factorial, prod

from check_individual_lookup import integer, require

EDIT = "exact-weighted-sequence-edit"
RANK = "exact-multiset-permutation-rank"
TASKS = {EDIT: 14, RANK: 14}
PROPERTY_CHUNK_SIZE = {RANK: 3}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1


def sequence(raw, limit):
    require(type(raw) is list and len(raw) <= limit, "transformation sequence size")
    return tuple(map(integer, raw))


def inputs(slug, arguments):
    fields = {"values"} if slug == RANK else {"left", "right", "insertion", "deletion", "replacement"}
    require(type(arguments) is dict and set(arguments) == fields, "transformation argument fields")
    if slug == RANK:
        return (sequence(arguments["values"], 24),)
    return (sequence(arguments["left"], 12), sequence(arguments["right"], 12),
            *(integer(arguments[k]) for k in ("insertion", "deletion", "replacement")))


def weighted_edit_oracle(left, right, insertion, deletion, replacement):
    if min(insertion, deletion, replacement) < 0:
        return "error cost\n"
    # Dijkstra on the alignment graph, independently of rolling rows,
    # with precise costs and an explicit no-replacement cost on matches.
    pending = [(0, 0, 0)]
    settled = set()
    while pending:
        cost, i, j = heappop(pending)
        if (i, j) in settled:
            continue
        settled.add((i, j))
        if (i, j) == (len(left), len(right)):
            return f"ok {cost}\n"
        if i < len(left):
            heappush(pending, (cost + deletion, i + 1, j))
        if j < len(right):
            heappush(pending, (cost + insertion, i, j + 1))
        if i < len(left) and j < len(right):
            delta = replacement if left[i] != right[j] else 0
            heappush(pending, (cost + delta, i + 1, j + 1))
    raise AssertionError("every finite sequence is reachable by insertions and deletions")


def distinct_permutations(counts):
    # Quotient of factorials recomputed from the remaining inventory. No
    # multiplicative update from the previous block count is used.
    return factorial(sum(counts.values())) // prod(factorial(v) for v in counts.values())


def rank_oracle(values):
    counts = Counter(values)
    rank = 0
    for value in values:
        for candidate in counts:
            if candidate >= value or counts[candidate] == 0:
                continue
            counts[candidate] -= 1
            rank += distinct_permutations(counts)
            counts[candidate] += 1
        counts[value] -= 1
    return f"{rank}\n"


def expected_output(slug, arguments):
    oracle = rank_oracle if slug == RANK else weighted_edit_oracle
    return oracle(*inputs(slug, arguments))


def list_literal(values):
    return "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"


def render_harness(slug, arguments):
    first, *other = inputs(slug, arguments)
    literal = list_literal(first)
    if slug == RANK:
        return (f"bind original = {literal};\n"
                "bind rank = multiset_permutation_rank(original);\n"
                f"assert(original == {literal});\n"
                "print(rank);\n")
    right, ins, delete, sub = other
    destination = list_literal(right)
    return (f"bind original = {literal};\nbind target = {destination};\n"
            f"bind outcome = exact_weighted_edit(original, target, {ins}, {delete}, {sub});\n"
            f"assert(original == {literal});\nassert(target == {destination});\n"
            'match on outcome { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v); } }\n')


def rank_args(values):
    return {"values": list(map(str, values))}


def edit_args(left, right, ins, delete, sub):
    return {"left": list(map(str, left)), "right": list(map(str, right)),
            "insertion": str(ins), "deletion": str(delete), "replacement": str(sub)}


def domains(slug):
    if slug == RANK:
        for length in range(6):
            for row in product((-3, 0, 2), repeat=length):
                yield rank_args(row)
        large = list(range(-12, 12))
        for shift in (0, 1, 4, 13, 17, 23):
            yield rank_args(large[shift:] + large[:shift])
            yield rank_args(list(reversed(large[shift:] + large[:shift])))
        for row in ((MINIMUM, MAXIMUM, MINIMUM, 0, MAXIMUM),
                    (MAXIMUM, MINIMUM) * 12, (5,) * 24, (1, 2, 1, 3, 2, 4) * 4):
            yield rank_args(row)
    elif slug == EDIT:
        rows = tuple(xs for length in range(3) for xs in product((-2, 3), repeat=length))
        costs = ((0, 0, 0), (0, 1, 4), (3, 0, 4), (1, 1, 1), (1, 3, 7),
                 (4, 2, 0), (1, 2, 2), (MAXIMUM, MAXIMUM, MAXIMUM))
        for left, right, cost in product(rows, rows, costs):
            yield edit_args(left, right, *cost)
        for length in (3, 6, 12):
            for cost in ((1, 4, 7), (MAXIMUM, MAXIMUM, MAXIMUM)):
                yield edit_args([MINIMUM]*length, [MAXIMUM]*length, *cost)
        for invalid in ((MINIMUM, 1, 2), (1, -1, 0), (1, 2, -1)):
            yield edit_args([], [], *invalid)
    else:
        raise ValueError(slug)


MUTANTS = {
    RANK: [
        ("rank_from_one", "empty", "var rank = bigint_from_integer(0);", "var rank = bigint_from_integer(1);"),
        ("count_equal_as_smaller", "all_equal", "if values[j] < value", "if values[j] <= value"),
        ("never_consume_inventory", "descending_three",
         "permutations = permutations * bigint_from_integer(matches) / remaining;",
         "permutations = permutations;"),
    ],
    EDIT: [
        ("charge_identical_symbols", "match_is_free", "if left[i] == right[j] { change = zero; }",
         "if left[i] != right[j] { change = zero; }"),
        ("use_delete_cost_for_first_row", "insertion_only", "previous[j] + ins", "previous[j] + del"),
        ("use_insert_cost_for_first_column", "deletion_only", "previous[0] + del", "previous[0] + ins"),
    ],
}
