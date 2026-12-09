"""Check a standalone Scarp frequent-thirds candidate on the pinned release."""

import argparse
from collections import Counter
import hashlib
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import tempfile

from check_individual_lookup import no_duplicates, require
from individual_quality import validate_learning

DATA = Path(__file__).resolve().parents[1] / "datasets/individual/0.0.8-alpha.1/heavy-thirds.json"
VERSION = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
ARCHIVE = f"scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz"
ARCHIVE_HASH = "9d13fa9c2393d477d8d0dc6093ef9ecc6255402f74486a201ebf3b87f3b16661"
WINDOWS_EXE_HASH = "094ed463d5188b5b9b072dd4bd44f817caf64744842ba86db3cc7e3ce9aecfdb"
URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}"
I64_MIN, I64_MAX = -(2**63), 2**63 - 1
BATCH = 16


def oracle(values):
    # This independent baseline has no candidate slots or cancellation.
    heavy = sorted(value for value, count in Counter(values).items() if 3 * count > len(values))
    return f"{len(heavy)}\n" + "".join(f"{value}\n" for value in heavy)


def literal(value):
    return "(-9223372036854775807 - 1)" if value == I64_MIN else str(value)


def harness(values):
    items = ", ".join(map(literal, values)) or "<integer>"
    return (
        f"bind answer = heavy_thirds([list: {items}]);\n"
        "print(list_len(answer));\n"
        "var i = 0;\n"
        "while i < list_len(answer) { print(answer[i]); i += 1; }\n"
    )


def validate(path=DATA):
    record = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    require(record["id"] == "scarp-task-heavy-thirds", "task identity")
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
        fields = case["arguments"]
        require(type(fields) is dict and set(fields) == {"values"}, f"{name}: argument fields")
        raw = fields["values"]
        require(type(raw) is list and len(raw) <= 64, f"{name}: input length")
        require(all(type(x) is str and re.fullmatch(r"-?(0|[1-9][0-9]{0,18})", x) for x in raw),
                f"{name}: integer spelling")
        values = tuple(map(int, raw))
        require(all(I64_MIN <= x <= I64_MAX and str(x) == spelling for x, spelling in zip(values, raw)),
                f"{name}: exact integer range and spelling")
        require(values not in seen and case["harness"] == harness(values), f"{name}: input or harness")
        expected = {"exit_code": 0, "stdout": oracle(values), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{name}: oracle")
        explicit[name] = values
        seen.add(values)
    require(len(explicit) == 19, "curated case inventory")
    return record, explicit, seen


def domains():
    # Four symbols guarantee that some canceling triples leave residuals
    # that do not qualify; include every order through length five.
    for length in range(6):
        yield from product((-2, 0, 1, 7), repeat=length)


MUTANTS = (
    ("allow_exact_third", "strict_boundary", "actual_a > threshold", "actual_a >= threshold"),
    ("skip_verification", "cancelled_survivor", "actual_a > threshold", "votes_a > 0"),
    ("preserve_slot_order", "reversed_slot_order", "if a < b", "if true"),
    ("drop_second_candidate", "second_slot_only", "if qualified_b { return [list: b]; }", ""),
    ("use_majority_threshold", "negative_pair", "count / 3", "count / 2"),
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
    with tempfile.TemporaryDirectory(prefix="scarp-heavy-thirds-") as temporary:
        directory = Path(temporary)
        source = directory / "thirds.srp"

        def execute(code):
            source.write_bytes(code.encode("utf-8"))
            process = subprocess.run([str(compiler), "exec", "--max-steps", "100000", "--", str(source)],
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
