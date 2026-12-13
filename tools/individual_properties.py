"""Deterministic, public qualification inputs; not additional training records.

Each task's generated domain is deliberately finite. The same source, expected
stdout, and exact dataset bytes are bound to the evidence report. No randomness
or compiler-generated expected values are used.
"""
import hashlib
import itertools
import json
import math
from check_individual_lookup import harness as list_harness, expected_output as list_oracle, require
from individual_quality import render_harness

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


def chunks(slug, data, oracle):
    generated = cases(slug, data, oracle)
    for offset in range(0, len(generated), CHUNK_SIZE):
        part = generated[offset:offset+CHUNK_SIZE]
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
        yield {"offset": offset, "case_ids": [c["id"] for c in part],
               "arguments_sha256": sha_text(canonical([c["arguments"] for c in part])),
               "source_sha256": sha_text(source), "source": source,
               "expected": {"exit_code": 0, "stdout": "".join(output), "stderr": ""}}


def identity(chunk):
    return {k: v for k, v in chunk.items() if k != "source"}


def verify_task(path, data, evidence, oracle):
    require(evidence["task"] == data["id"], "task identity")
    require(evidence["dataset_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest(), "dataset hash")
    planned = list(chunks(path.stem, data, oracle))
    require(len(evidence["chunks"]) == len(planned), "chunk coverage")
    for plan, actual in zip(planned, evidence["chunks"], strict=True):
        require(set(actual) == {*identity(plan), "actual", "passed"}, "chunk fields")
        # Python equates False, 0.0 and 0. Offsets and exit status are
        # integer fields in the evidence format, even for the first chunk.
        require(type(actual["offset"]) is int, "chunk offset type")
        expected = actual["expected"]
        require(type(expected) is dict and type(expected.get("exit_code")) is int, "expected exit code type")
        require({k: actual[k] for k in identity(plan)} == identity(plan), "chunk identity or expected output")
        outcome = actual["actual"]
        require(type(outcome.get("exit_code")) is int, "exit code type")
        require(actual["passed"] is True and outcome == plan["expected"], "property execution mismatch")
    count = sum(len(p["case_ids"]) for p in planned)
    require(type(evidence["case_count"]) is int and evidence["case_count"] == count, "case count")
    return count


def run_properties(rows, oracle, execute, args):
    reports = []
    for path, data in rows:
        evidence = []
        for chunk in chunks(path.stem, data, oracle):
            actual = execute(args, chunk["source"])
            evidence.append({**identity(chunk), "actual": actual, "passed": actual == chunk["expected"]})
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
