"""Validate and replay the standalone balanced binary span candidate."""

import argparse
import hashlib
import itertools
import json
import re
import subprocess
import tempfile
from pathlib import Path

from check_individual_lookup import no_duplicates, require
from individual_quality import validate_learning

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/individual/0.0.8-alpha.1/longest-balanced-binary-span.json"
PIN = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
WINDOWS_EXE_SHA256 = "094ed463d5188b5b9b072dd4bd44f817caf64744842ba86db3cc7e3ce9aecfdb"
CHUNK = 20


def oracle(xs):
    if any(x not in (0, 1) for x in xs):
        return "none\n"
    first_position = {0: 0}
    balance = 0
    best = None
    for end, value in enumerate(xs, 1):
        balance += 2 * value - 1
        if balance in first_position:
            start = first_position[balance]
            candidate = (start, end)
            if best is None or (start - end, start) < (best[0] - best[1], best[0]):
                best = candidate
        else:
            first_position[balance] = end
    return "none\n" if best is None else f"some {best[0]} {best[1]}\n"


def harness(xs):
    literal = "[list: " + (", ".join(str(x) for x in xs) if xs else "<integer>") + "]"
    return (
        f"bind original = {literal};\n"
        "bind answer: option<list<integer>> = longest_balanced_binary_span(original);\n"
        'match on answer { case Some(v) { print("some", v[0], v[1]); } '
        'case None { print("none"); } }\n'
        f"assert(original == {literal});\n"
    )


def validate():
    record = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    require(record["id"] == "scarp-task-longest-balanced-binary-span", "task identity")
    pin = record["compiler"]
    require(pin["version"] == PIN and pin["commit"] == COMMIT, "release pin")
    require(record["validation"] == {"status": "pending"}, "review gate")
    require(record["license_status"] == "pending_review", "license review gate")
    require(record["reference"].startswith(record["signature"] + " {"), "reference signature")
    validate_learning(record)
    explicit = {}
    seen = set()
    for case in record["cases"]:
        name = case["id"]
        require(re.fullmatch(r"[a-z][a-z_0-9]*", name) and name not in explicit, "case identity")
        args = case["arguments"]
        require(set(args) == {"xs"} and type(args["xs"]) is list and len(args["xs"]) <= 32, name)
        raw = args["xs"]
        require(all(type(x) is str and re.fullmatch(r"-?(0|[1-9][0-9]{0,18})", x) for x in raw), name)
        xs = tuple(map(int, raw))
        require(tuple(map(str, xs)) == tuple(raw), f"{name}: noncanonical integers")
        require(all(-(2**63) <= x < 2**63 for x in xs), f"{name}: out of integer range")
        require(xs not in seen and case["harness"] == harness(xs), f"{name}: duplicate or harness")
        want = {"exit_code": 0, "stdout": oracle(xs), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == want, f"{name}: oracle")
        explicit[name] = xs
        seen.add(xs)
    require(len(explicit) == 16, "curated case inventory")
    return record, explicit, seen


def replay(compiler, record, explicit, seen):
    require(hashlib.sha256(compiler.read_bytes()).hexdigest() == WINDOWS_EXE_SHA256, "compiler SHA-256 mismatch")
    version = subprocess.run([str(compiler), "--version"], check=True, capture_output=True, text=True, timeout=15)
    require(version.stdout.strip() == f"scarp {PIN}" and not version.stderr, "compiler version mismatch")
    with tempfile.TemporaryDirectory(prefix="balanced-span-") as temporary:
        source = Path(temporary) / "input.srp"

        def execute(code):
            source.write_bytes(code.encode("utf-8"))
            p = subprocess.run(
                [str(compiler), "exec", "--max-steps", "100000", "--", str(source)],
                cwd=temporary, capture_output=True, text=True, encoding="utf-8",
                stdin=subprocess.DEVNULL, timeout=15,
            )
            require(p.returncode == 0 and not p.stderr, f"compiler failed: {p.returncode}: {p.stderr}")
            return p.stdout

        require(execute("print(42);\n") == "42\n", "smoke test")
        reference = record["reference"] + "\n"
        for name, xs in explicit.items():
            require(execute(reference + harness(xs)) == oracle(xs), f"{name}: live result")

        generated = [
            xs for size in range(9) for xs in itertools.product((0, 1), repeat=size)
            if xs not in seen
        ]
        for offset in range(0, len(generated), CHUNK):
            functions, calls, output = [], [], []
            for index, xs in enumerate(generated[offset:offset + CHUNK], offset):
                name = f"property_{index:04d}"
                marker = "@scarp-property:" + name
                functions.append(f'funcra {name}() -> unit {{\nprint("{marker}");\n' + harness(xs) + "}\n")
                calls.append(name + "();\n")
                output.append(marker + "\n" + oracle(xs))
            require(execute(reference + "".join(functions + calls)) == "".join(output), f"properties at {offset}")

        mutants = (
            ("choose_latest_tie", "earliest_tie", "end - start > best_length", "end - start >= best_length"),
            ("accept_nonbinary", "invalid_tail", "if xs[i] != 1 {", "if false {"),
            ("inclusive_right", "pair_zero_first", "best_start + best_length", "best_start + best_length - 1"),
        )
        for name, case, old, new in mutants:
            require(reference.count(old) == 1, f"{name}: ambiguous mutation")
            xs = explicit[case]
            output = execute(reference.replace(old, new) + harness(xs))
            require(output != oracle(xs), f"{name}: invalid implementation passed")

    print(f"{len(explicit)} curated cases, {len(generated)} exhaustive properties, {len(mutants)} rejected mutants")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="official Windows x64 v0.0.8-alpha.1 scarp.exe")
    args = parser.parse_args()
    record, explicit, seen = validate()
    print(f"{len(explicit)} curated case declarations match the independent oracle")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), record, explicit, seen)
