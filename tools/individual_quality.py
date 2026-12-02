"""Typed input and executable harness checks plus behavioral mutation specifications."""
import json
from check_individual_lookup import require, integer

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


def render_harness(slug, a):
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
    if slug == "exact-factorial":
        fields(a, "n")
        n = scalar(a["n"], "integer")
        return (f"bind answer = factorial_exact({n});\n"
                'match on answer { case Err(e) { print("error", e); } case Ok(v) { print("ok", v); } }\n')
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
    "safe-list-index": [("constant_index", "interior_negative", "list_get(xs, index)", "list_get(xs, 0)")],
    "generic-map-lookup": [("always_missing", "integer_hit", "return map_get(items, key);", "return new option<V>::None();")],
    "safe-array-replace": [("no_update", "middle", "Some(array_set(xs, index, value))", "Some(xs)"),
                           ("reject_last", "last", "index >= 3", "index >= 2")],
    "layered-map-value": [("reverse_precedence", "both", "if map_contains(primary, key) { return map_get(primary, key); }\n    return map_get(secondary, key);", "if map_contains(secondary, key) { return map_get(secondary, key); }\n    return map_get(primary, key);")],
    "rename-map-key": [("retain_source", "ordinary", "map_set(map_remove(xs, old_key), new_key, value)", "map_set(xs, new_key, value)"),
                       ("ignore_collision", "collision", 'if map_contains(xs, new_key) { return new result<map<string, integer>, string>::Err("collision"); }', "")],
    "first-match-position": [("return_payload", "duplicate", "Some(i)", "Some(target)"), ("skip_first", "first_zero", "var i = 0;", "var i = 1;")],
    "median-three-integers": [("middle_argument", "permutation_1", None, "    return b;")],
    "normalize-rational": [("no_reduction", "ordinary", "bind divisor = integer_gcd(n, d);", "bind divisor = 1;"),
                           ("negative_denominator", "negative_d", "(-(n / divisor), -(d / divisor))", "(n / divisor, d / divisor)")],
    "generic-option-default": [("always_default", "integer_zero", "case Some(v) { return v; }", "case Some(v) { return fallback; }")],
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
