"""Typed input and executable harness checks plus behavioral mutation specifications."""
import json
from check_individual_lookup import require, integer

import individual_sequence_algorithms as sequence_algorithms
import individual_exact_graphs as exact_graphs
import individual_exact_geometry as exact_geometry
import individual_exact_counting as exact_counting
import individual_exact_transformations as exact_transformations
import individual_exact_optimization as exact_optimization
import individual_exact_witnesses as exact_witnesses
import individual_exact_combinatorics as exact_combinatorics
import individual_exact_sweeps as exact_sweeps

TYPES = {"integer": int, "boolean": bool, "string": str}
I64_MIN, I64_MAX = -(2**63), 2**63 - 1


def scalar(value, kind):
    require(kind in TYPES and type(value) is TYPES[kind], "wrong scalar type")
    if kind == "integer":
        require(I64_MIN <= value <= I64_MAX, "integer range")
    if kind == "string":
        require(len(value) <= 1024 and all(ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xDFFF for c in value), "unsupported string")
        return json.dumps(value, ensure_ascii=False)
    return str(value).lower() if kind == "boolean" else str(value)


def bounded(value, limit=1000000):
    require(type(value) is int and -limit <= value <= limit, "bounded integer")
    return str(value)


def map_literal(pairs, k="string", v="integer"):
    require(type(pairs) is list and len(pairs) <= 64, "map length")
    parts, keys = [], set()
    for pair in pairs:
        require(type(pair) is list and len(pair) == 2, "map entry")
        key, value = pair
        a, b = scalar(key, k), scalar(value, v)
        require(a not in keys, "duplicate map key")
        keys.add(a)
        parts.append(f"{a}: {b}")
    require(k in TYPES and v in TYPES, "map types")
    return "[map: " + (", ".join(parts) if parts else f"<{k}, {v}>") + "]"


def sequence(xs, kind):
    require(type(xs) is list and (len(xs) == 3 if kind == "array" else len(xs) <= 64), "sequence shape")
    return f"[{kind}: " + (", ".join(bounded(x) for x in xs) if xs else "<integer>") + "]"


OPTION_MATCH = 'match on answer { case Some(v) { print("some", v); } case None { print("none"); } }\n'


def option_harness(call, kind):
    return f"bind answer: option<{kind}> = {call};\n" + OPTION_MATCH


def fields(a, *names):
    require(type(a) is dict and set(a) == set(names), "unexpected argument fields")


def ordered_rows(rows):
    require(type(rows) is list and len(rows) <= 32, "merge input length")
    result, previous = [], None
    for row in rows:
        require(type(row) is list and len(row) == 2, "expected key/payload row")
        key = integer(row[0])
        require(previous is None or previous <= key, "merge input is not sorted")
        previous = key
        result.append(f"({key}, {scalar(row[1], 'string')})")
    return "[list: " + (", ".join(result) if result else "<tuple<integer, string>>") + "]"


def render_harness(slug, a):
    if slug in exact_sweeps.TASKS:
        return exact_sweeps.render_harness(slug, a)
    if slug in exact_combinatorics.TASKS:
        return exact_combinatorics.render_harness(slug, a)
    if slug in exact_witnesses.TASKS:
        return exact_witnesses.render_harness(slug, a)
    if slug in exact_optimization.TASKS:
        return exact_optimization.render_harness(slug, a)
    if slug in exact_transformations.TASKS:
        return exact_transformations.render_harness(slug, a)
    if slug in exact_counting.TASKS:
        return exact_counting.render_harness(slug, a)
    if slug in exact_geometry.TASKS:
        return exact_geometry.render_harness(slug, a)
    if slug in exact_graphs.TASKS:
        return exact_graphs.render_harness(slug, a)
    if slug in sequence_algorithms.TASKS:
        return sequence_algorithms.render_harness(slug, a)
    if slug == "generic-map-lookup":
        fields(a, "k", "v", "xs", "key")
        return option_harness(f'fetch_value({map_literal(a["xs"], a["k"], a["v"])}, {scalar(a["key"], a["k"])})', a["v"])
    if slug == "safe-array-replace":
        fields(a, "xs", "i", "v")
        xs, i, v = sequence(a["xs"], "array"), integer(a["i"]), bounded(a["v"])
        return (f"bind original = {xs};\nbind answer = replace_at(original, {i}, {v});\nassert(original == {xs});\n"
                'match on answer { case Some(v) { print("some", v[0], v[1], v[2]); } case None { print("none"); } }\n')
    if slug == "layered-map-value":
        fields(a, "p", "s", "key")
        p, s, k = map_literal(a["p"]), map_literal(a["s"]), scalar(a["key"], "string")
        return f"bind p = {p};\nbind s = {s};\n" + option_harness(f"layered(p, s, {k})", "integer") + f"assert(p == {p});\nassert(s == {s});\n"
    if slug == "rename-map-key":
        fields(a, "xs", "old", "next")
        xs, old, new = map_literal(a["xs"]), scalar(a["old"], "string"), scalar(a["next"], "string")
        keys = list(dict.fromkeys([*(p[0] for p in a["xs"]), a["old"], a["next"], "__absent__"]))
        require("__absent__" not in [*(p[0] for p in a["xs"]), a["old"], a["next"]], "probe must be absent")
        probes = "".join(f'    match on map_get(m, {scalar(k, "string")}) {{ case Some(v) {{ print("some", v); }} case None {{ print("none"); }} }}\n' for k in keys)
        return (f"bind original = {xs};\nbind answer = rename_key(original, {old}, {new});\nassert(original == {xs});\n"
                'match on answer { case Err(e) { print("error", e); } case Ok(m) { print("ok", map_len(m));\n' + probes + "} }\n")
    if slug == "first-match-position":
        fields(a, "xs", "target")
        xs, target = sequence(a["xs"], "list"), bounded(a["target"])
        return f"bind original = {xs};\n" + option_harness(f"first_position(original, {target})", "integer") + f"assert(original == {xs});\n"
    if slug == "median-three-integers":
        fields(a, "values")
        require(type(a["values"]) is list and len(a["values"]) == 3, "median arity")
        return "print(median_three(" + ", ".join(str(integer(x)) for x in a["values"]) + "));\n"
    if slug == "exact-continued-fraction":
        fields(a, "coefficients")
        coefficients = a["coefficients"]
        require(type(coefficients) is list and len(coefficients) <= 16,
                "continued fraction coefficient count")
        values = [integer(value) for value in coefficients]
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                "bind answer = exact_continued_fraction(original);\n"
                f"assert(original == {literal});\n"
                'match on answer { case Err(e) { print("error", e); } '
                'case Ok(pair) { print("ok", pair[0], pair[1]); } }\n')
    if slug == "normalize-rational":
        fields(a, "n", "d")
        return (f'bind answer = normalize_ratio({bounded(a["n"])}, {bounded(a["d"])});\n'
                'match on answer { case Err(e) { print("error", e); } case Ok(v) { print("ok", v[0], v[1]); } }\n')
    if slug == "generic-option-default":
        fields(a, "type", "present", "value", "fallback")
        kind = a["type"]
        require(type(a["present"]) is bool, "presence type")
        fallback = scalar(a["fallback"], kind)
        if a["present"]:
            ctor = f'Some({scalar(a["value"], kind)})'
        else:
            require(a["value"] is None, "absent payload")
            ctor = "None()"
        return f'bind actual: {kind} = resolve_optional(new option<{kind}>::{ctor}, {fallback});\nprint("value", actual);\n'
    if slug == "exact-polynomial-value-derivative":
        fields(a, "coefficients", "x")
        coefficients = a["coefficients"]
        require(type(coefficients) is list and len(coefficients) <= 12,
                "polynomial coefficient count")
        values = [integer(value) for value in coefficients]
        x = integer(a["x"])
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                f"bind evaluation = exact_polynomial_at(original, {x});\n"
                f"assert(original == {literal});\n"
                "print(evaluation[0], evaluation[1]);\n")
    if slug == "exact-factorial":
        fields(a, "n")
        n = scalar(a["n"], "integer")
        return (f"bind answer = factorial_exact({n});\n"
                'match on answer { case Err(e) { print("error", e); } case Ok(v) { print("ok", v); } }\n')
    if slug == "encode-integer-runs":
        fields(a, "xs")
        require(type(a["xs"]) is list and len(a["xs"]) <= 64, "run input length")
        xs = ", ".join(str(integer(x)) for x in a["xs"]) if a["xs"] else "<integer>"
        return (f"bind original = [list: {xs}];\n"
                "bind runs = encode_runs(original);\n"
                f"assert(original == [list: {xs}]);\n"
                "print(list_len(runs));\n"
                "var index = 0;\n"
                "while index < list_len(runs) {\n"
                "    bind run = runs[index];\n"
                "    print(run[0], run[1]);\n"
                "    index += 1;\n"
                "}\n")
    if slug == "merge-sorted-runs":
        fields(a, "left", "right")
        left, right = ordered_rows(a["left"]), ordered_rows(a["right"])
        return (f"bind left = {left};\nbind right = {right};\n"
                "bind merged = merge_sorted(left, right);\n"
                f"assert(left == {left});\nassert(right == {right});\n"
                "print(list_len(merged));\n"
                "var index = 0;\n"
                "while index < list_len(merged) {\n"
                "    bind entry = merged[index];\n"
                "    print(entry[0], entry[1]);\n"
                "    index += 1;\n"
                "}\n")
    if slug == "sorted-equal-range":
        fields(a, "xs", "target")
        require(type(a["xs"]) is list and len(a["xs"]) <= 64, "search input length")
        values = [integer(value) for value in a["xs"]]
        require(all(lo <= hi for lo, hi in zip(values, values[1:])), "search input is not sorted")
        target = integer(a["target"])
        xs = ", ".join(map(str, values)) if values else "<integer>"
        return (f"bind original = [list: {xs}];\n"
                f"bind span = equal_range(original, {target});\n"
                f"assert(original == [list: {xs}]);\n"
                "print(span[0], span[1]);\n")
    if slug == "longest-nondecreasing-span":
        fields(a, "xs")
        require(type(a["xs"]) is list and len(a["xs"]) <= 64, "span input length")
        values = [integer(value) for value in a["xs"]]
        xs = ", ".join(map(str, values)) if values else "<integer>"
        return (f"bind original = [list: {xs}];\n"
                "bind span = longest_span(original);\n"
                f"assert(original == [list: {xs}]);\n"
                "print(span[0], span[1]);\n")
    if slug == "sorted-multiset-intersection":
        fields(a, "left", "right")
        literals = {}
        for name in ("left", "right"):
            values = a[name]
            require(type(values) is list and len(values) <= 64, f"{name}: invalid intersection length")
            numbers = [integer(value) for value in values]
            require(all(x <= y for x, y in zip(numbers, numbers[1:])), f"{name}: unsorted intersection input")
            literals[name] = "[list: " + (", ".join(map(str, numbers)) if numbers else "<integer>") + "]"
        left, right = literals["left"], literals["right"]
        return (f"bind left = {left};\nbind right = {right};\n"
                "bind shared = intersect_sorted(left, right);\n"
                f"assert(left == {left});\nassert(right == {right});\n"
                "print(list_len(shared));\n"
                "var index = 0;\n"
                "while index < list_len(shared) {\n"
                "    print(shared[index]);\n"
                "    index += 1;\n"
                "}\n")
    if slug == "closed-missing-intervals":
        fields(a, "xs", "lower", "upper")
        lower, upper = integer(a["lower"]), integer(a["upper"])
        require(lower <= upper, "gap bounds are inverted")
        require(type(a["xs"]) is list and len(a["xs"]) <= 64, "gap input length")
        values = [integer(value) for value in a["xs"]]
        require(all(lo <= hi for lo, hi in zip(values, values[1:])), "gap input is not sorted")
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                f"bind gaps = missing_intervals(original, {lower}, {upper});\n"
                f"assert(original == {literal});\n"
                "print(list_len(gaps));\n"
                "var i = 0;\n"
                "while i < list_len(gaps) {\n"
                "    bind gap = gaps[i];\n"
                "    print(gap[0], gap[1]);\n"
                "    i += 1;\n"
                "}\n")
    if slug == "rotate-list-signed":
        fields(a, "xs", "offset")
        require(type(a["xs"]) is list and len(a["xs"]) <= 64, "rotation input length")
        values = [integer(value) for value in a["xs"]]
        offset = integer(a["offset"])
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                f"bind rotated = rotate_right(original, {offset});\n"
                f"assert(original == {literal});\n"
                "print(list_len(rotated));\n"
                "var i = 0;\n"
                "while i < list_len(rotated) {\n"
                "    print(rotated[i]);\n"
                "    i += 1;\n"
                "}\n")
    if slug == "minimum-grid-route":
        fields(a, "height", "width", "cells")
        h, w, xs = a["height"], a["width"], a["cells"]
        require(type(h) is int and type(w) is int and 1 <= h <= 6 and 1 <= w <= 6, "grid dimensions")
        require(type(xs) is list and len(xs) == h * w, "grid cell count")
        literal = "[list: " + ", ".join(bounded(x) for x in xs) + "]"
        return (f"bind original = {literal};\n"
                f"bind best = min_route_cost(original, {h}, {w});\n"
                f"assert(original == {literal});\n"
                "print(best);\n")
    if slug == "unicode-common-prefix":
        fields(a, "texts")
        texts = a["texts"]
        require(type(texts) is list and len(texts) <= 12, "text list size")
        quoted = [scalar(text, "string") for text in texts]
        require(all(len(text) <= 32 for text in texts), "text scalar count")
        literal = "[list: " + (", ".join(quoted) if quoted else "<string>") + "]"
        return (f"bind original = {literal};\n"
                "bind prefix = scalar_prefix(original);\n"
                f"assert(original == {literal});\n"
                "print(text_len(prefix));\n"
                "print(prefix);\n")
    if slug == "modular-prefix-sums":
        fields(a, "xs", "modulus")
        xs, modulus = a["xs"], integer(a["modulus"])
        require(modulus > 0, "positive modulus required")
        require(type(xs) is list and len(xs) <= 64, "prefix input length")
        values = [integer(value) for value in xs]
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                f"bind residues = modular_prefixes(original, {modulus});\n"
                f"assert(original == {literal});\n"
                "print(list_len(residues));\n"
                "var i = 0;\n"
                "while i < list_len(residues) {\n"
                "    print(residues[i]);\n"
                "    i += 1;\n"
                "}\n")
    if slug == "stable-two-key-order":
        fields(a, "jobs")
        require(type(a["jobs"]) is list and len(a["jobs"]) <= 12, "job count")
        values = []
        for row in a["jobs"]:
            require(type(row) is list and len(row) == 2, "job key pair")
            deadline, priority = map(integer, row)
            values.append(f"({deadline}, {priority})")
        literal = "[list: " + (", ".join(values) if values else "<tuple<integer, integer>>") + "]"
        return (f"bind original = {literal};\n"
                "bind order = job_order(original);\n"
                f"assert(original == {literal});\n"
                "print(list_len(order));\n"
                "var i = 0;\n"
                "while i < list_len(order) {\n"
                "    print(order[i]);\n"
                "    i += 1;\n"
                "}\n")
    if slug == "earliest-longest-increasing-subsequence":
        fields(a, "xs")
        xs = a["xs"]
        require(type(xs) is list and len(xs) <= 16, "subsequence input length")
        values = [integer(value) for value in xs]
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                "bind witness = earliest_lis(original);\n"
                f"assert(original == {literal});\n"
                "print(list_len(witness));\n"
                "var i = 0;\n"
                "while i < list_len(witness) {\n"
                "    print(witness[i]);\n"
                "    i += 1;\n"
                "}\n")
    if slug == "weighted-interval-schedule":
        fields(a, "jobs")
        jobs = a["jobs"]
        require(type(jobs) is list and len(jobs) <= 12, "schedule input length")
        rows = []
        for job in jobs:
            require(type(job) is list and len(job) == 3, "schedule job arity")
            start, end, weight = map(integer, job)
            require(start < end, "schedule interval must have positive length")
            rows.append(f"({start}, {end}, {weight})")
        literal = "[list: " + (", ".join(rows) if rows else "<tuple<integer, integer, integer>>") + "]"
        return (f"bind original = {literal};\n"
                "bind answer = schedule_profit(original);\n"
                f"assert(original == {literal});\n"
                "print(answer);\n")
    if slug == "maximum-circular-sum":
        fields(a, "xs")
        xs = a["xs"]
        require(type(xs) is list and len(xs) <= 64, "circular sum input length")
        values = [integer(value) for value in xs]
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                "bind answer: option<bigint> = max_circular_sum(original);\n"
                f"assert(original == {literal});\n" + OPTION_MATCH)
    if slug == "exact-binomial":
        fields(a, "n", "k")
        n, k = integer(a["n"]), integer(a["k"])
        return (f"bind answer = binomial_exact({n}, {k});\n"
                'match on answer { case Err(e) { print("error", e); } case Ok(v) { print("ok", v); } }\n')
    if slug == "next-greater-index":
        fields(a, "xs")
        xs = a["xs"]
        require(type(xs) is list and len(xs) <= 64, "next-greater input length")
        values = [integer(value) for value in xs]
        literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
        return (f"bind original = {literal};\n"
                "bind indices = next_greater(original);\n"
                f"assert(original == {literal});\n"
                "print(list_len(indices));\n"
                "var i = 0;\n"
                "while i < list_len(indices) {\n"
                "    print(indices[i]);\n"
                "    i += 1;\n"
                "}\n")
    raise ValueError(slug)


def validate_learning(data):
    info = data["learning"]
    require(set(info) == {"concepts", "invariant", "approach", "pitfalls", "boundary_reason", "usage"}, "learning fields")
    require(type(info["concepts"]) is list and len(set(info["concepts"])) >= 3, "concepts")
    require(type(info["pitfalls"]) is list and len(set(info["pitfalls"])) >= 2, "pitfalls")
    require(all(type(x) is str and x.strip() for x in [*info["concepts"], *info["pitfalls"], info["invariant"], info["approach"], info["boundary_reason"], info["usage"]]), "learning text")


# Each incorrect program is deliberately well typed. A kill requires a successful
# compiler execution with different stdout, not a syntax error or infrastructure failure.
MUTANTS = {
    **sequence_algorithms.MUTANTS,
    **exact_graphs.MUTANTS,
    **exact_geometry.MUTANTS,
    **exact_counting.MUTANTS,
    **exact_transformations.MUTANTS,
    **exact_optimization.MUTANTS,
    **exact_witnesses.MUTANTS,
    **exact_combinatorics.MUTANTS,
    **exact_sweeps.MUTANTS,
    "safe-list-index": [("constant_index", "interior_negative", "list_get(xs, index)", "list_get(xs, 0)")],
    "generic-map-lookup": [("always_missing", "integer_hit", "return map_get(items, key);", "return new option<V>::None();")],
    "safe-array-replace": [("no_update", "middle", "Some(array_set(xs, index, value))", "Some(xs)"),
                           ("reject_last", "last", "index >= 3", "index >= 2")],
    "layered-map-value": [("reverse_precedence", "both", "if map_contains(primary, key) { return map_get(primary, key); }\n    return map_get(secondary, key);", "if map_contains(secondary, key) { return map_get(secondary, key); }\n    return map_get(primary, key);")],
    "rename-map-key": [("retain_source", "ordinary", "map_set(map_remove(xs, old_key), new_key, value)", "map_set(xs, new_key, value)"),
                       ("ignore_collision", "collision", 'if map_contains(xs, new_key) { return new result<map<string, integer>, string>::Err("collision"); }', "")],
    "first-match-position": [("return_payload", "duplicate", "Some(i)", "Some(target)"), ("skip_first", "first_zero", "var i = 0;", "var i = 1;")],
    "median-three-integers": [("middle_argument", "permutation_1", None, "    return b;")],
    "exact-continued-fraction": [
        ("allow_trailing_one", "trailing_one", "if size > 1 and coefficients[size - 1] == 1",
         "if size > 1 and coefficients[size - 1] == 0"),
        ("lose_fraction_denominator", "half", "denominator = numerator;",
         "denominator = bigint_from_integer(1);"),
        ("skip_integer_part", "negative_first", "while i > 0", "while i > 1"),
    ],
    "normalize-rational": [("no_reduction", "ordinary", "bind divisor = integer_gcd(n, d);", "bind divisor = 1;"),
                           ("negative_denominator", "negative_d", "(-(n / divisor), -(d / divisor))", "(n / divisor, d / divisor)")],
    "generic-option-default": [("always_default", "integer_zero", "case Some(v) { return v; }", "case Some(v) { return fallback; }")],
    "sorted-equal-range": [
        ("always_exclude_matches", "interior_duplicates", "insertion_boundary(xs, target, true)",
         "insertion_boundary(xs, target, false)"),
        ("always_include_matches", "all_equal", "insertion_boundary(xs, target, false)",
         "insertion_boundary(xs, target, true)"),
    ],
    "sorted-multiset-intersection": [
        ("skip_equal_pairs", "matching_singletons", "if lv < rv", "if lv <= rv"),
        ("reuse_right_match", "left_excess", "i += 1;\n            j += 1;",
         "i += 1;"),
    ],
    "earliest-longest-increasing-subsequence": [
        ("accept_equal_values", "all_equal",
         "return previous < following;", "return previous <= following;"),
        ("ignore_completion", "initial_decoy",
         "if usable and suffix[i] >= remaining", "if usable"),
        ("forbid_exact_completion", "already_increasing",
         "suffix[i] >= remaining", "suffix[i] > remaining"),
    ],
    "weighted-interval-schedule": [
        ("require_strict_gap", "touching_endpoints",
         "if earlier[1] <= job[0]", "if earlier[1] < job[0]"),
        ("accept_overlap", "identical_intervals",
         "if earlier[1] <= job[0]", "if earlier[1] >= job[0]"),
        ("drop_alternative_skip", "greedy_trap",
         "if take > skip { winner = take; }", "winner = take;"),
    ],
    "maximum-circular-sum": [
        ("skip_wrap", "wrap_wins", "if across_cut > best", "if across_cut < best"),
        ("permit_empty", "all_negative", "if best < zero", "if best >= zero"),
        ("minimum_instead_of_maximum", "interior_wins", "if high + x > x", "if high + x < x"),
    ],
    "exact-binomial": [
        ("zero_instead_of_unit", "zero_choose_zero",
         "var coefficient = bigint_from_integer(1);", "var coefficient = bigint_from_integer(0);"),
        ("divide_before_multiply", "nontrivial_division",
         "(coefficient * numerator) / bigint_from_integer(i)",
         "(coefficient / bigint_from_integer(i)) * numerator"),
        ("omit_upper_k_guard", "outside_k_high", "if k < 0 or k > n", "if k < 0"),
    ],
    "next-greater-index": [
        ("allow_equal", "equal_then_higher", "if xs[candidate] > xs[i]",
         "if xs[candidate] >= xs[i]"),
        ("first_lower_instead", "increasing", "if xs[candidate] > xs[i]",
         "if xs[candidate] < xs[i]"),
    ],
    "stable-two-key-order": [
        ("reverse_priority", "priority_tie", "return left[1] > right[1];",
         "return left[1] < right[1];"),
        ("unstable_equal_keys", "all_ties", "return left[1] > right[1];",
         "return left[1] >= right[1];"),
    ],
    "modular-prefix-sums": [
        ("exclude_wrap_boundary", "exact_wrap", "if residue >= wrap", "if residue > wrap"),
        ("clamp_negative_remainder", "negative_first", "if reduced < 0 { reduced += modulus; }",
         "if reduced < 0 { reduced = 0; }"),
    ],
    "unicode-common-prefix": [
        ("ignore_last_text", "late_mismatch", "while j < list_len(texts)",
         "while j + 1 < list_len(texts)"),
        ("discard_matching_lengths", "astral_then_differ", "lower = middle;",
         "upper = middle - 1;"),
    ],
    "minimum-grid-route": [
        ("skip_origin", "single_cell", "best = list_push(best, cells[0]);",
         "best = list_push(best, 0);"),
        ("maximize_interior", "choose_cheaper_branch", "if above < from_left",
         "if above > from_left"),
    ],
    "rotate-list-signed": [
        ("ignore_negative_offsets", "negative_offset", "if shift < 0 { shift += size; }",
         "if shift < 0 { shift = 0; }"),
        ("rotate_left", "positive_offset", "var source = (size - shift) % size;",
         "var source = shift;"),
    ],
    "closed-missing-intervals": [
        ("drop_interior_singletons", "singleton_gaps",
         "if value > cursor", "if value - 1 > cursor"),
        ("drop_tail", "remaining_tail", "return list_push(gaps, (cursor, upper));",
         "return gaps;"),
    ],
    "longest-nondecreasing-span": [
        ("prefer_last_on_ties", "earliest_tie", "if end - start > best_end - best_start",
         "if end - start >= best_end - best_start"),
        ("split_equal_values", "flat", "if xs[i] < xs[i - 1]", "if xs[i] <= xs[i - 1]"),
    ],
    "merge-sorted-runs": [
        ("reverse_tie_priority", "cross_list_ties", "left[i][0] <= right[j][0]", "left[i][0] < right[j][0]"),
        ("truncate_right_tail", "right_tail", "while j < list_len(right)", "while j + 1 < list_len(right)"),
    ],
    "encode-integer-runs": [
        ("drop_final_run", "tail_group", "return list_push(runs, (value, count));", "return runs;"),
        ("split_equal_values", "all_equal", "if xs[i] == value", "if xs[i] != value"),
    ],
    "exact-polynomial-value-derivative": [
        ("reverse_degree_order", "linear",
         "coefficients[i]", "coefficients[list_len(coefficients) - 1 - i]"),
        ("drop_coupled_term", "zero_point",
         "derivative = derivative * x + value;", "derivative = derivative * x;"),
        ("use_new_value", "negative_point",
         "derivative = derivative * x + value;\n        value = value * x + bigint_from_integer(coefficients[i]);",
         "value = value * x + bigint_from_integer(coefficients[i]);\n        derivative = derivative * x + value;"),
    ],
    "exact-factorial": [("exclude_endpoint", "n_5", "while i <= n", "while i < n"), ("zero_accumulator", "n_0", "bigint_from_integer(1)", "bigint_from_integer(0)")],
}


def mutations(slug, data):
    cases = {c["id"]: c for c in data["cases"]}
    for name, case_id, old, new in MUTANTS[slug]:
        source = data["reference"]
        if old is None:
            mutant = data["signature"] + " {\n" + new + "\n}\n"
        else:
            require(source.count(old) == 1, f"{slug}/{name}: mutation target must be unique")
            mutant = source.replace(old, new, 1)
        require(mutant != source, "unchanged mutant")
        yield name, cases[case_id], mutant
