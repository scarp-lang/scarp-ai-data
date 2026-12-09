"""Check a standalone Scarp wiggle-subsequence candidate on the pinned release."""

import argparse
from itertools import groupby
import hashlib
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import tempfile

from check_individual_lookup import no_duplicates, require
from individual_quality import validate_learning

DATA = Path(__file__).resolve().parents[1] / "datasets/individual/0.0.8-alpha.1/wiggle-summary.json"
VERSION = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
ARCHIVE = f"scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz"
ARCHIVE_HASH = "9d13fa9c2393d477d8d0dc6093ef9ecc6255402f74486a201ebf3b87f3b16661"
WINDOWS_EXE_HASH = "094ed463d5188b5b9b072dd4bd44f817caf64744842ba86db3cc7e3ce9aecfdb"
URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}"
I64_MIN, I64_MAX = -(2**63), 2**63 - 1
BATCH = 12


def oracle(values):
    if len(values) > 128:
        return "error input_limit\n"
    if len(values) > 12:
        # Large fixtures have only two distinct values. Any strict
        # alternation picks at most one index from each maximal run,
        # and picking exactly one from each run is always feasible.
        require(len(set(values)) <= 2, "large fixture outside two-value oracle")
        runs = [sum(1 for _ in group) for _, group in groupby(values)]
        ways = 1
        for length in runs:
            ways *= length
        return f"ok {len(runs)} {ways}\n"
    best = ways = 0
    for mask in range(1 << len(values)):
        chosen = [value for i, value in enumerate(values) if mask & (1 << i)]
        signs = [(right > left) - (right < left) for left, right in zip(chosen, chosen[1:])]
        if 0 in signs or any(a == b for a, b in zip(signs, signs[1:])):
            continue
        if len(chosen) > best:
            best, ways = len(chosen), 1
        elif len(chosen) == best:
            ways += 1
    return f"ok {best} {ways}\n"


def signed_integer(value):
    require(type(value) is str and re.fullmatch(r"-?(0|[1-9][0-9]{0,18})", value),
            "signed integer spelling")
    result = int(value)
    require(I64_MIN <= result <= I64_MAX and str(result) == value, "signed integer range or spelling")
    return result


def expand_arguments(fields):
    require(type(fields) is dict, "argument fields")
    if set(fields) == {"values"}:
        raw = fields["values"]
        require(type(raw) is list and len(raw) <= 12, "explicit fixture length")
        return tuple(map(signed_integer, raw))
    require(set(fields) == {"alternating_runs"}, "argument fields")
    runs = fields["alternating_runs"]
    require(type(runs) is dict and set(runs) == {"first", "second", "lengths"}, "run fields")
    first, second = map(signed_integer, (runs["first"], runs["second"]))
    require(first != second, "run values must differ")
    lengths = runs["lengths"]
    require(type(lengths) is list and 1 <= len(lengths) <= 129, "run inventory")
    require(all(type(length) is int and 1 <= length <= 128 for length in lengths), "run length")
    require(sum(lengths) <= 129, "expanded fixture length")
    return tuple((first, second)[i % 2] for i, length in enumerate(lengths)
                 for _ in range(length))


def literal(value):
    return "(-9223372036854775807 - 1)" if value == I64_MIN else str(value)


def harness(values):
    items = ", ".join(map(literal, values)) or "<integer>"
    return (
        f"bind answer = wiggle_summary([list: {items}]);\n"
        'match on answer { case Err(e) { print("error", e); } '
        'case Ok(pair) { print("ok", pair[0], pair[1]); } }\n'
    )


def validate(path=DATA):
    record = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    require(record["id"] == "scarp-task-wiggle-summary", "task identity")
    require(record["validation"] == {"status": "pending"}, "validation review gate")
    require(record["license_status"] == "pending_review", "license review gate")
    require(record["compiler"] == {
        "version": VERSION, "commit": COMMIT, "archive_url": URL, "archive_sha256": ARCHIVE_HASH,
    }, "release pin")
    require(record["reference"].startswith(record["signature"] + " {"), "reference signature")
    validate_learning(record)
    explicit, seen = {}, set()
    for case in record["cases"]:
        name = case["id"]
        require(type(name) is str and re.fullmatch(r"[a-z][a-z_0-9]*", name), "case identity")
        require(name not in explicit, "duplicate case ID")
        values = expand_arguments(case["arguments"])
        require(values not in seen and case["harness"] == harness(values), f"{name}: input or harness")
        expected = {"exit_code": 0, "stdout": oracle(values), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{name}: oracle")
        explicit[name] = values
        seen.add(values)
    require(len(explicit) == 21, "curated case inventory")
    return record, explicit, seen


def domains():
    for length in range(7):
        yield from product((-1, 0, 1), repeat=length)


MUTANTS = (
    ("accept_equals", "all_equal", "if current > previous", "if current >= previous"),
    ("extend_wrong_sign", "increasing", "wiggle_extend(downs[i])", "wiggle_extend(ups[i])"),
    ("forget_tied_ways", "increasing", "best[1] + next[1]", "best[1]"),
    ("one_singleton_only", "all_equal", "bigint_from_integer(count)", "one"),
    ("drop_empty_witness", "empty", "Ok((0, one))", "Ok((0, zero))"),
    ("ignore_last_down", "decreasing", "wiggle_accumulate(wiggle_accumulate(best, up), down)",
     "wiggle_accumulate(best, up)"),
)

def verify_binary(compiler):
    with compiler.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == WINDOWS_EXE_HASH,
                "compiler SHA-256 mismatch")
    version = subprocess.run([str(compiler), "--version"], check=True, capture_output=True,
                             text=True, timeout=15)
    require(version.stdout.strip() == f"scarp {VERSION}" and not version.stderr, "compiler version mismatch")


def replay(compiler, record, explicit, seen):
    verify_binary(compiler)
    with tempfile.TemporaryDirectory(prefix="scarp-wiggle-") as temporary:
        directory = Path(temporary)
        source = directory / "wiggle.srp"

        def execute(code):
            source.write_bytes(code.encode("utf-8"))
            process = subprocess.run([str(compiler), "exec", "--max-steps", "2000000", "--", str(source)],
                                     cwd=directory, stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True, encoding="utf-8", timeout=25)
            require(process.returncode == 0 and not process.stderr,
                    f"runtime status {process.returncode}: {process.stderr}")
            return process.stdout

        require(execute("print(42);\n") == "42\n", "compiler smoke test")
        reference = record["reference"] + "\n"
        for name, values in explicit.items():
            require(execute(reference + harness(values)) == oracle(values), f"{name}: live result")
        cases = [values for values in domains() if values not in seen]
        for offset in range(0, len(cases), BATCH):
            functions, calls, expected = [], [], []
            for i, values in enumerate(cases[offset:offset + BATCH], offset):
                name = f"trial_{i:04d}"
                functions.append(f'funcra {name}() -> unit {{\nprint("@{name}");\n{harness(values)}}}\n')
                calls.append(f"{name}();\n")
                expected.append(f"@{name}\n{oracle(values)}")
            require(execute(reference + "".join(functions + calls)) == "".join(expected),
                    f"generated properties at offset {offset}")
        for name, case_id, before, after in MUTANTS:
            require(reference.count(before) == 1, f"{name}: mutation target is not unique")
            values = explicit[case_id]
            actual = execute(reference.replace(before, after, 1) + harness(values))
            require(actual != oracle(values), f"{name}: mutant survived")
    print(f"{len(explicit)} curated, {len(cases)} exhaustive, {len(MUTANTS)} rejected mutants")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="official Windows x64 v0.0.8-alpha.1 scarp.exe")
    args = parser.parse_args()
    record, explicit, seen = validate()
    print(f"{len(explicit)} curated declarations independently validated")
    if args.compiler is not None:
        replay(args.compiler.resolve(strict=True), record, explicit, seen)
