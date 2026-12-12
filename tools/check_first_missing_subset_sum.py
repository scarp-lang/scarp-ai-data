#!/usr/bin/env python3
"""Replay a release-pinned candidate and check it against independent Python."""
import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import re
import subprocess
import tempfile

DATASET = Path(__file__).resolve().parents[1] / (
    "datasets/individual/0.0.8-alpha.2/first-missing-subset-sum.json"
)
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
ARCHIVE_SHA = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
BINARY_SHA = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
MIN = -(1 << 63)
MAX = (1 << 63) - 1
ID = "scarp-task-first-missing-subset-sum"
FUNCTION = "first_missing_subset_sum"
SIGNATURE = (
    "pure funcra first_missing_subset_sum(values: list<integer>) "
    "-> result<tuple<bigint, integer>, string>"
)


def checked_values(encoded):
    """Fixtures use strings so JS tooling cannot round signed 64-bit inputs."""
    if not isinstance(encoded, list):
        raise ValueError("values must be a JSON list")
    values = []
    for token in encoded:
        if not isinstance(token, str) or re.fullmatch(r"0|-?[1-9][0-9]*", token) is None:
            raise ValueError("each value must be a canonical decimal string")
        if len(token) > 20:
            raise ValueError("signed 64-bit input exceeded")
        value = int(token)
        if not MIN <= value <= MAX:
            raise ValueError("signed 64-bit input exceeded")
        values.append(value)
    return tuple(values)


def expected_output(values):
    if len(values) > 64:
        return "error length\n"
    if any(x <= 0 for x in values):
        return "error nonpositive\n"
    reach = used = 0
    for value in sorted(values):
        if value > reach + 1:
            break
        reach += value
        used += 1
    return f"ok {reach + 1} {used}\n"


def brute_gap(values):
    """Independent bitset DP, intended for small total input sums."""
    if any(x <= 0 for x in values) or sum(values) > 4096:
        raise ValueError("bounded positive inputs required for bitset oracle")
    reachable = 1
    for value in values:
        reachable |= reachable << value
    gap = 1
    while reachable & (1 << gap):
        gap += 1
    return gap, sum(x < gap for x in values)


def harness(values, indent=""):
    literals = ", ".join(map(str, values)) if values else "<integer>"
    literal = f"[list: {literals}]"
    return "\n".join(
        indent + line
        for line in (
            f"bind original = {literal};",
            f"bind answer = {FUNCTION}(original);",
            f"assert(original == {literal});",
            'match on answer { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v[0], v[1]); } }',
        )
    ) + "\n"


def validate_dataset(data):
    if data.get("format") != "scarp-individual-task/v1" or data.get("id") != ID:
        raise ValueError("unexpected task ID or format")
    if data.get("intended_use") != "curated_training_candidate":
        raise ValueError("unexpected task usage")
    if data.get("signature") != SIGNATURE or not data["reference"].startswith(SIGNATURE + " {"):
        raise ValueError("unexpected signature")
    p = data["compiler"]
    if (p["version"], p["commit"], p["archive_sha256"]) != (VERSION, COMMIT, ARCHIVE_SHA):
        raise ValueError("compiler pin mismatch")
    if data.get("license_status") != "pending_review" or data.get("validation") != {"status": "pending"}:
        raise ValueError("candidate must remain pending human review")
    if not data.get("cases"):
        raise ValueError("no curated cases")
    seen_keys = set()
    seen_inputs = set()
    for case in data["cases"]:
        values = checked_values(case["arguments"]["values"])
        key = case["id"]
        if not isinstance(key, str) or not key or key in seen_keys or values in seen_inputs:
            raise ValueError("candidate cases must have unique IDs and inputs")
        seen_inputs.add(values)
        seen_keys.add(key)
        if case["harness"] != harness(values):
            raise ValueError(f"{key}: canonical harness mismatch")
        want = {"exit_code": 0, "stdout": expected_output(values), "stderr": ""}
        if case["expected"] != want:
            raise ValueError(f"{key}: oracle mismatch")
    return seen_inputs


def systematic(curated):
    rng = random.Random(12132026)
    cases = {p for n in range(7) for p in product((1, 2, 3, 5), repeat=n)}
    for n in range(1, 65):
        powers = tuple(1 << j for j in range(min(n, 63))) + (MAX,) * max(n - 63, 0)
        prefixes = (
            powers,
            tuple(reversed(powers)),
            (1,) * n,
            (1, 1, 1, 4) * (n // 4) + (1,) * (n % 4),
            tuple(range(1, n + 1)),
        )
        cases.update(prefixes)
        for _ in range(13):
            values = tuple(rng.choice((1, 2, 3, 4, 6, 9, MAX - 1, MAX)) for _ in range(n))
            cases.update((values, values[::-1]))
            cases.add(tuple(rng.randint(1, 8) for _ in range(n)))
        values = list(powers)
        rng.shuffle(values)
        cases.add(tuple(values))
        i = n // 2
        cases.add((*powers[:i], 0, *powers[i + 1 :]))
        cases.add((*powers[:i], -1, *powers[i + 1 :]))
    for n in range(65, 71):
        cases.update(((1,) * n, (MAX,) * n, (0,) + (1,) * (n - 1)))
    return sorted(cases - curated, key=lambda x: (len(x), x))


# Mutants are required to compile successfully but fail the real output oracle.
MUTATIONS = (
    ("reject-cap", "if n > 64", "if n >= 64"),
    ("accept-zero", "if values[j] <= 0", "if values[j] < 0"),
    ("accept-negative", "if values[j] <= 0", "if values[j] == 0"),
    ("skip-equal-gap", "if value > gap", "if value >= gap"),
    ("start-at-two", "var gap = bigint_from_integer(1)", "var gap = bigint_from_integer(2)"),
    ("ignore-copies", "gap += value * bigint_from_integer(copies)", "gap += value"),
    ("count-distinct", "consumed += copies", "consumed += 1"),
    ("choose-largest", "if not found or x < next", "if not found or x > next"),
    ("revisit-prior", "if x > previous", "if x >= previous"),
    ("premature-gap", "if value > gap", "if value > gap + bigint_from_integer(1)"),
    ("advance-gap-off-by-one", "gap += value * bigint_from_integer(copies)",
     "gap += value * bigint_from_integer(copies) + bigint_from_integer(1)"),
)


def mutated(source, before, after):
    if source.count(before) != 1:
        raise ValueError("mutation anchor must match exactly once")
    return source.replace(before, after)


def verify_artifacts(binary, archive):
    for file, sha in ((binary, BINARY_SHA), (archive, ARCHIVE_SHA)):
        if hashlib.sha256(file.read_bytes()).hexdigest() != sha:
            raise RuntimeError(f"checksum mismatch: {file.name}")
    version = subprocess.run([binary, "--version"], capture_output=True, check=True, timeout=10)
    if version.stdout != f"scarp {VERSION}\n".encode() or version.stderr:
        raise RuntimeError("compiler version mismatch")


def replay(binary, reference, cases, file, step_limit=True):
    # Generated invocations have separate lexical scopes, not a single shared binding.
    script = reference + "\n" + "".join("{\n" + harness(c, "    ") + "}\n" for c in cases)
    file.write_text(script, encoding="utf-8")
    run = subprocess.run([binary, "verify", file], capture_output=True, timeout=35)
    if run.returncode or run.stdout or run.stderr:
        raise RuntimeError(f"static replay failed: {run!r}")
    flags = ["--max-steps", "20000000"] if step_limit else []
    run = subprocess.run([binary, "exec", *flags, file], capture_output=True, timeout=35)
    if run.returncode or run.stderr:
        raise RuntimeError(f"actual replay failed: {run!r}")
    return run.stdout.decode()


def run_all(binary, dataset):
    curated_set = validate_dataset(dataset)
    curated = [checked_values(c["arguments"]["values"]) for c in dataset["cases"]]
    generated = systematic(curated_set)
    checked = 0
    with tempfile.TemporaryDirectory() as d:
        file = Path(d) / "candidate.srp"
        ref = dataset["reference"]
        for cases in (curated, generated):
            for i in range(0, len(cases), 12):
                block = cases[i:i+12]
                want = "".join(expected_output(c) for c in block)
                if replay(binary, ref, block, file) != want:
                    raise RuntimeError(f"actual CLI mismatch on {block!r}")
                for c in block:
                    if len(c) <= 64 and all(x > 0 for x in c) and sum(c) <= 4096:
                        gap, used = brute_gap(c)
                        if expected_output(c) != f"ok {gap} {used}\n":
                            raise RuntimeError("two independent oracles disagree")
                        checked += 1
        max_chain = tuple(1 << i for i in range(63)) + (MAX,)
        exact = f"ok {2 * MAX + 1} 64\n"
        if replay(binary, ref, [max_chain], file, step_limit=False) != exact:
            raise RuntimeError("maximal BigInt chain must complete under published default work")
        want = "".join(expected_output(c) for c in curated)
        killed = []
        for label, before, after in MUTATIONS:
            bad = mutated(ref, before, after)
            if replay(binary, bad, curated, file) == want:
                raise RuntimeError(f"mutant survived: {label}")
            killed.append(label)
    print(f"{len(curated)} curated, {len(generated)} systematic, {checked} bitset-checked inputs")
    print(f"{len(killed)} compiling wrong-output mutants rejected: {', '.join(killed)}")
    print(f"Default work, 64-item BigInt chain: {exact.strip()}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiler", type=Path, required=True)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--dataset", type=Path, default=DATASET)
    args = p.parse_args()
    binary = args.compiler.resolve()
    verify_artifacts(binary, args.archive.resolve())
    run_all(binary, json.loads(args.dataset.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
