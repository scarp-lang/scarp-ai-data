"""Deterministic, public qualification inputs; not additional training records.

Each task's generated domain is deliberately finite. The same source, expected
stdout, and exact dataset bytes are bound to the evidence report. No randomness
or compiler-generated expected values are used.
"""
import hashlib
import itertools
import json
import math
from subprocess import SubprocessError
from check_individual_lookup import harness as list_harness, expected_output as list_oracle, require
from individual_quality import render_harness

import individual_sequence_algorithms as sequence_algorithms
import individual_exact_graphs as exact_graphs
import individual_exact_geometry as exact_geometry
import individual_exact_counting as exact_counting
import individual_exact_transformations as exact_transformations
import individual_exact_optimization as exact_optimization
import individual_exact_witnesses as exact_witnesses
import individual_exact_combinatorics as exact_combinatorics
import individual_exact_sweeps as exact_sweeps

CHUNK_SIZE = 12
MIN, MAX = -(2**63), 2**63 - 1
ALPHABET = (-1, 0, 1)
VALUES = {"integer": (-2, 0, 7), "boolean": (False, True), "string": ("", "Scarp", "नमस्ते")}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sequences():
    for length in range(4):
        for xs in itertools.product(ALPHABET, repeat=length):
            yield list(xs)


def domains(slug):
    if slug in exact_sweeps.TASKS:
        yield from exact_sweeps.domains(slug)
        return
    if slug in exact_combinatorics.TASKS:
        yield from exact_combinatorics.domains(slug)
        return
    if slug in exact_witnesses.TASKS:
        yield from exact_witnesses.domains(slug)
        return
    if slug in exact_optimization.TASKS:
        yield from exact_optimization.domains(slug)
        return
    if slug in exact_transformations.TASKS:
        yield from exact_transformations.domains(slug)
        return
    if slug in exact_counting.TASKS:
        yield from exact_counting.domains(slug)
        return
    if slug in exact_geometry.TASKS:
        yield from exact_geometry.domains(slug)
        return
    if slug in exact_graphs.TASKS:
        yield from exact_graphs.domains(slug)
        return
    if slug in sequence_algorithms.TASKS:
        yield from sequence_algorithms.domains(slug)
        return
    if slug == "safe-list-index":
        for xs in sequences():
            for index in range(-1, len(xs) + 2):
                yield {"xs": list(map(str, xs)), "index": str(index)}
        for index in (MIN, MAX):
            yield {"xs": ["-1", "0", "1"], "index": str(index)}
    elif slug == "generic-map-lookup":
        for k, v in itertools.product(VALUES, repeat=2):
            keys, vals = VALUES[k], VALUES[v]
            for key, value in itertools.product(keys, vals):
                yield {"k": k, "v": v, "xs": [[key, value]], "key": key}
                yield {"k": k, "v": v, "xs": [], "key": key}
            # Compare both key orders with distinct entries, including absent
            # lookups when the key domain contains at least three values.
            entries = [[keys[0], vals[0]], [keys[1], vals[-1]]]
            for order in (entries, entries[::-1]):
                for key in keys:
                    yield {"k": k, "v": v, "xs": order, "key": key}
    elif slug == "safe-array-replace":
        for xs, index, value in itertools.product(itertools.product((-1, 1), repeat=3), range(-1, 4), (0, 1)):
            yield {"xs": list(xs), "i": str(index), "v": value}
    elif slug == "layered-map-value":
        states = ([], [["x", 0]], [["x", -1]], [["x", 1]], [["y", 7]])
        for p, s, key in itertools.product(states, states, ("x", "y")):
            yield {"p": p, "s": s, "key": key}
    elif slug == "rename-map-key":
        entries = [("a", 0), ("b", -1), ("c", 1)]
        for size in range(4):
            for subset in itertools.combinations(entries, size):
                for old, new in itertools.product(("a", "b", "c", "d"), repeat=2):
                    yield {"xs": [list(pair) for pair in subset], "old": old, "next": new}
    elif slug == "first-match-position":
        for xs in sequences():
            for target in (-1, 0, 1, 2):
                yield {"xs": xs, "target": target}
    elif slug == "median-three-integers":
        for values in itertools.product((MIN, -1, 0, 1, MAX), repeat=3):
            yield {"values": list(map(str, values))}
    elif slug == "exact-continued-fraction":
        yield {"coefficients": []}
        for first in (MIN, -4, -1, 0, 1, 4, MAX):
            for length in range(4):
                for tail in itertools.product((-1, 0, 1, 2, 3), repeat=length):
                    yield {"coefficients": list(map(str, (first, *tail)))}
        for first in (MIN, -1, 0, 1, MAX):
            for tail in ((1,) * 14 + (2,), (MAX,) * 15, (2, MAX) * 7 + (2,)):
                yield {"coefficients": list(map(str, (first, *tail)))}
    elif slug == "normalize-rational":
        for n, d in itertools.product(range(-4, 5), repeat=2):
            yield {"n": n, "d": d}
        for n, d in ((999999, -1000000), (-1000000, 999999), (1000000, -1), (-1, 1000000)):
            yield {"n": n, "d": d}
    elif slug == "generic-option-default":
        for kind, values in VALUES.items():
            for fallback in values:
                yield {"type": kind, "present": False, "value": None, "fallback": fallback}
                for value in values:
                    yield {"type": kind, "present": True, "value": value, "fallback": fallback}
    elif slug == "encode-integer-runs":
        for length in range(5):
            for xs in itertools.product((-1, 0, 1), repeat=length):
                yield {"xs": list(map(str, xs))}
        for left, right in itertools.permutations((MIN, 0, MAX), 2):
            yield {"xs": list(map(str, (left, left, right, left, right, right)))}
    elif slug == "merge-sorted-runs":
        keys = [combo for length in range(3)
                for combo in itertools.combinations_with_replacement((-1, 0, 1), length)]
        for left, right in itertools.product(keys, repeat=2):
            yield {"left": [[str(key), f"L{i}"] for i, key in enumerate(left)],
                   "right": [[str(key), f"R{i}"] for i, key in enumerate(right)]}
        for outer, inner in ((MIN, MAX), (MAX, MIN)):
            yield {"left": [[str(outer), "L"]],
                   "right": [[str(key), f"R{i}"] for i, key in enumerate(sorted((outer, inner)))]}
    elif slug == "sorted-equal-range":
        for length in range(5):
            for values in itertools.combinations_with_replacement((-2, 0, 2), length):
                for target in range(-3, 4):
                    yield {"xs": list(map(str, values)), "target": str(target)}
        for xs in ((MIN, MIN, 0, MAX), (MIN, 0, MAX, MAX)):
            for target in (MIN, MIN + 1, MAX - 1, MAX):
                yield {"xs": list(map(str, xs)), "target": str(target)}
    elif slug == "longest-nondecreasing-span":
        for length in range(6):
            for xs in itertools.product(ALPHABET, repeat=length):
                yield {"xs": list(map(str, xs))}
        for xs in ((MIN, MIN, MAX), (MAX, MIN, MAX), (MIN, 0, MAX, MIN, 0, MAX)):
            yield {"xs": list(map(str, xs))}
    elif slug == "sorted-multiset-intersection":
        ordered = [seq for length in range(4)
                   for seq in itertools.combinations_with_replacement(ALPHABET, length)]
        ordered.extend(((MIN, MIN, MAX), (MIN, MAX, MAX), (MIN, 0, MAX)))
        for left, right in itertools.product(ordered, repeat=2):
            yield {"left": list(map(str, left)), "right": list(map(str, right))}
    elif slug == "closed-missing-intervals":
        bounds = tuple(itertools.combinations_with_replacement(range(-2, 3), 2))
        for length in range(5):
            for values in itertools.combinations_with_replacement(ALPHABET, length):
                for lower, upper in bounds:
                    yield {"xs": list(map(str, values)), "lower": str(lower), "upper": str(upper)}
        for values in ((MIN, MIN, MAX), (MIN + 1, MAX - 1), (MIN, 0, MAX)):
            for lower, upper in ((MIN, MAX), (MIN, MIN + 1), (MAX - 1, MAX)):
                yield {"xs": list(map(str, values)), "lower": str(lower), "upper": str(upper)}
    elif slug == "earliest-longest-increasing-subsequence":
        for length in range(7):
            for values in itertools.product(ALPHABET, repeat=length):
                yield {"xs": list(map(str, values))}
        for values in itertools.product((MIN, 0, MAX), repeat=4):
            yield {"xs": list(map(str, values))}
        for values in (tuple(range(16)), tuple(range(16, 0, -1)),
                       (MAX,) * 16, (MAX, MIN) * 8, (MIN, MAX) * 8,
                       (MAX, *range(14), MIN)):
            yield {"xs": list(map(str, values))}
    elif slug == "weighted-interval-schedule":
        universe = ((-3, 0, 7), (-3, 0, -1), (-1, 2, 10),
                    (0, 1, 5), (1, 2, 6), (2, 5, 4))
        for length in range(4):
            for jobs in itertools.product(universe, repeat=length):
                yield {"jobs": [list(map(str, row)) for row in jobs]}
        extremes = ((MIN, -1, MAX), (-1, 0, MAX), (0, MAX, MAX), (MIN, MAX, MIN))
        for jobs in itertools.permutations(extremes):
            yield {"jobs": [list(map(str, row)) for row in jobs]}
        for weight in (MIN, -1, 0, 1, MAX):
            competing = [(2*i, 2*i+2, weight) for i in range(12)]
            yield {"jobs": [list(map(str, row)) for row in competing[::-1]]}
    elif slug == "maximum-circular-sum":
        for length in range(6):
            for values in itertools.product(ALPHABET, repeat=length):
                yield {"xs": list(map(str, values))}
        for values in itertools.product((MIN, -1, 0, 1, MAX), repeat=3):
            yield {"xs": list(map(str, values))}
        for values in ((MAX,) * 64, (MIN,) * 64, (MAX, MIN) * 32,
                       (MAX,) * 31 + (MIN,) + (MAX,) * 32, tuple(range(-32, 32))):
            yield {"xs": list(map(str, values))}
    elif slug == "exact-binomial":
        pairs = itertools.chain(
            ((n, k) for n in range(17) for k in range(-1, n + 2)),
            ((n, k) for n in (31, 65, 67, 100, 127, 199, 200)
             for k in (0, 1, 2, n // 2 - 1, n // 2, n // 2 + 1, n - 2, n - 1, n, n + 1)),
            itertools.product((MIN, -1, 0, 1, 199, 200, 201, MAX), (MIN, -1, 0, 1, 200, MAX)),
        )
        for n, k in pairs:
            yield {"n": str(n), "k": str(k)}
    elif slug == "next-greater-index":
        for length in range(6):
            for values in itertools.product(ALPHABET, repeat=length):
                yield {"xs": list(map(str, values))}
        for values in itertools.product((MIN, 0, MAX), repeat=3):
            yield {"xs": list(map(str, values))}
        for values in (tuple(range(64)), tuple(range(63, -1, -1)), (MAX, MIN) * 32):
            yield {"xs": list(map(str, values))}
    elif slug == "stable-two-key-order":
        types = tuple(itertools.product((-1, 1), repeat=2))
        for length in range(4):
            for rows in itertools.product(types, repeat=length):
                yield {"jobs": [list(map(str, pair)) for pair in rows]}
        extremes = ((MIN, MIN), (MIN, MAX), (MAX, MIN), (MAX, MAX), (0, 0))
        for rows in itertools.product(extremes, repeat=3):
            yield {"jobs": [list(map(str, pair)) for pair in rows]}
        yield {"jobs": [list(map(str, pair)) for pair in (extremes * 3)[::-1][:12]]}
    elif slug == "modular-prefix-sums":
        for values in sequences():
            for modulus in (1, 2, 3, 7, MAX):
                yield {"xs": list(map(str, values)), "modulus": str(modulus)}
        extremes = (MIN, MIN + 1, -1, 0, 1, MAX - 1, MAX)
        for values in itertools.product(extremes, repeat=2):
            for modulus in (2, MAX - 1, MAX):
                yield {"xs": list(map(str, values)), "modulus": str(modulus)}
        for values in ((MAX - 1,) * 64, (MIN, MAX) * 32):
            yield {"xs": list(map(str, values)), "modulus": str(MAX)}
    elif slug == "unicode-common-prefix":
        words = ("", "a", "aa", "aé", "é", "e\u0301", "🌍a", "🌍é")
        for count in range(4):
            for texts in itertools.product(words, repeat=count):
                yield {"texts": list(texts)}
        for scalar in ("a", "é", "न", "🌍", "\u0301"):
            yield {"texts": [scalar * 31 + "x", scalar * 31 + "y"]}
            yield {"texts": [scalar * 32] * 12}
    elif slug == "minimum-grid-route":
        for h, w in ((1, 1), (1, 3), (3, 1), (2, 2), (2, 3), (3, 2)):
            alphabet = ALPHABET if h * w <= 4 else (-1, 1)
            for values in itertools.product(alphabet, repeat=h * w):
                yield {"height": h, "width": w, "cells": list(values)}
        for phase in range(12):
            yield {"height": 6, "width": 6,
                   "cells": [((i * (phase + 1)) % 7 - 3) * 100000 for i in range(36)]}
    elif slug == "rotate-list-signed":
        for values in sequences():
            n = len(values)
            for offset in sorted({MIN, MAX, -2*n-1, -n, -1, 0, 1, n, 2*n+1}):
                yield {"xs": list(map(str, values)), "offset": str(offset)}
        for offset in (MIN, MAX, -63, 64, 65):
            yield {"xs": list(map(str, range(64))), "offset": str(offset)}
    elif slug == "exact-polynomial-value-derivative":
        for length in range(5):
            for coefficients in itertools.product(ALPHABET, repeat=length):
                for x in (-3, -1, 0, 1, 3):
                    yield {"coefficients": list(map(str, coefficients)), "x": str(x)}
        for coefficients in itertools.product((MIN, 0, MAX), repeat=3):
            for x in (MIN, -1, 0, 1, MAX):
                yield {"coefficients": list(map(str, coefficients)), "x": str(x)}
        for coefficients in ((MAX,) * 12, (MIN, MAX) * 6, (0,) * 11 + (MAX,)):
            for x in (MIN, MAX):
                yield {"coefficients": list(map(str, coefficients)), "x": str(x)}
    elif slug == "exact-factorial":
        for n in (MIN, -2, *range(101), 102, MAX):
            yield {"n": n}
    else:
        raise ValueError(slug)


def expected(slug, a, oracle):
    if slug == "safe-list-index":
        return list_oracle(list(map(int, a["xs"])), int(a["index"]))
    return oracle(slug, a)


def harness(slug, a):
    if slug == "safe-list-index":
        return list_harness(list(map(int, a["xs"])), int(a["index"]))
    return render_harness(slug, a)


def cases(slug, data, oracle):
    # Exclude both existing curated inputs and duplicate generated inputs.
    seen = {canonical(c["arguments"]) for c in data["cases"]}
    out = []
    for a in domains(slug):
        key = canonical(a)
        if key in seen:
            continue
        seen.add(key)
        code, stdout = harness(slug, a), expected(slug, a, oracle)
        out.append({"id": f"property_{len(out):04d}", "arguments": a,
                    "harness": code, "stdout": stdout})
    require(len(out) >= 10, f"{slug}: insufficient generated coverage")
    return out


def render_chunk(data, part, offset):
    # Scope each case independently so original harnesses can reuse names.
    # Marker lines make order and case membership explicit in stdout.
    functions, calls, output = [], [], []
    for case in part:
        name = case["id"]
        marker = "@scarp-property:" + name
        functions.append(f'funcra {name}() -> unit {{\n    print("{marker}");\n' + case["harness"] + "}\n")
        calls.append(name + "();\n")
        output.append(marker + "\n" + case["stdout"])
    source = data["reference"] + "\n" + "".join(functions) + "\n" + "".join(calls)
    return {"offset": offset, "case_ids": [c["id"] for c in part],
            "arguments_sha256": sha_text(canonical([c["arguments"] for c in part])),
            "source_sha256": sha_text(source), "source": source,
            "expected": {"exit_code": 0, "stdout": "".join(output), "stderr": ""}}


def plans(slug, data, oracle):
    generated = cases(slug, data, oracle)
    # BigInt distance bisection can span the full 64-bit signed gap;
    # keep each report chunk inside the unchanged compiler work limit.
    chunk_sizes = {sequence_algorithms.PAIR: 4, **exact_geometry.PROPERTY_CHUNK_SIZE,
                   **exact_counting.PROPERTY_CHUNK_SIZE,
                   **exact_transformations.PROPERTY_CHUNK_SIZE, **exact_optimization.PROPERTY_CHUNK_SIZE,
                   **exact_witnesses.PROPERTY_CHUNK_SIZE, **exact_combinatorics.PROPERTY_CHUNK_SIZE,
                   **exact_sweeps.PROPERTY_CHUNK_SIZE}
    chunk_size = chunk_sizes.get(slug, CHUNK_SIZE)
    for offset in range(0, len(generated), chunk_size):
        part = generated[offset:offset + chunk_size]
        yield render_chunk(data, part, offset), part


def chunks(slug, data, oracle):
    for chunk, _ in plans(slug, data, oracle):
        yield chunk


def diagnose_chunk(data, chunk, members, execute, args):
    """Replay each member unchanged once; never reinterpret the batch result."""
    label = f"{data['id']}/offset={chunk['offset']}"
    failed, unavailable = 0, 0
    for member in members:
        isolated = render_chunk(data, [member], chunk["offset"])
        key = f"{label}/{member['id']} args_sha256={isolated['arguments_sha256']}"
        try:
            actual = execute(args, isolated["source"])
        except (OSError, SubprocessError, ValueError) as exc:
            unavailable += 1
            print(f"{key}: isolated replay unavailable ({type(exc).__name__})", flush=True)
            continue
        mismatched = [k for k, value in isolated["expected"].items()
                      if type(actual.get(k)) is not type(value) or actual[k] != value]
        if mismatched:
            failed += 1
            print(f"{key}: isolated mismatch ({', '.join(mismatched)})", flush=True)
    if not failed and not unavailable:
        print(f"{label}: all {len(members)} isolated cases passed; batch failure not reproduced in isolation",
              flush=True)
    else:
        print(f"{label}: {failed} isolated failures, {unavailable} replays unavailable",
              flush=True)


def identity(chunk):
    return {k: v for k, v in chunk.items() if k != "source"}


def matches_outcome(actual, expected):
    # Python admits both False == 0 and 0.0 == 0. A compiler report's
    # process status is an integer, never a boolean or floating-point number.
    return (type(actual) is dict and actual.keys() == expected.keys()
            and all(type(actual[key]) is type(value) and actual[key] == value
                    for key, value in expected.items()))


def verify_task(path, data, evidence, oracle):
    require(evidence["task"] == data["id"], "task identity")
    require(evidence["dataset_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest(), "dataset hash")
    planned = list(chunks(path.stem, data, oracle))
    require(len(evidence["chunks"]) == len(planned), "chunk coverage")
    for plan, actual in zip(planned, evidence["chunks"], strict=True):
        require(set(actual) == {*identity(plan), "actual", "passed"}, "chunk fields")
        require(type(actual["offset"]) is int, "chunk identity: offset must be an integer")
        require(type(actual["expected"]) is dict
                and type(actual["expected"].get("exit_code")) is int,
                "property expectation: invalid exit code type")
        require({k: actual[k] for k in identity(plan)} == identity(plan), "chunk identity or expected output")
        require(actual["passed"] is True and matches_outcome(actual["actual"], plan["expected"]),
                "property execution mismatch")
    count = sum(len(p["case_ids"]) for p in planned)
    require(type(evidence["case_count"]) is int and evidence["case_count"] == count, "case count")
    return count


def run_properties(rows, oracle, execute, args):
    reports = []
    diagnosed = False
    for path, data in rows:
        evidence = []
        for chunk, members in plans(path.stem, data, oracle):
            actual = execute(args, chunk["source"])
            passed = matches_outcome(actual, chunk["expected"])
            evidence.append({**identity(chunk), "actual": actual, "passed": passed})
            # Bound additional compiler starts independently of corpus size.
            # Keep the existing report format and the original batch outcome.
            if not passed and not diagnosed:
                diagnosed = True
                diagnose_chunk(data, chunk, members, execute, args)
        count = sum(len(c["case_ids"]) for c in evidence)
        passed = sum(len(c["case_ids"]) for c in evidence if c["passed"])
        reports.append({"task": data["id"], "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "case_count": count, "chunks": evidence})
        print(f"{data['id']}: {passed}/{count} generated property cases passed", flush=True)
    return reports


def verify_properties(rows, reports, oracle):
    require(len(rows) == len(reports), "task coverage")
    return sum(verify_task(path, data, evidence, oracle)
               for (path, data), evidence in zip(rows, reports, strict=True))
