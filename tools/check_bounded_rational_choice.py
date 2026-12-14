"""Check a standalone exact bounded rational selection candidate."""

import argparse
import hashlib
import itertools
import json
import math
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from check_individual_lookup import no_duplicates, require
from individual_quality import validate_learning

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/individual/0.0.8-alpha.1/bounded-rational-choice.json"
VERSION = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
EXE_SHA256 = "094ed463d5188b5b9b072dd4bd44f817caf64744842ba86db3cc7e3ce9aecfdb"
CHUNK = 20
FIELDS = ("lo_n", "lo_d", "hi_n", "hi_d")
SCARP_HARNESS = '''bind result_value = bounded_rational_choice({args});
match on result_value {{
    case Err(reason) {{ print("error", reason); }}
    case Ok(value) {{
        match on value {{
            case None {{ print("none"); }}
            case Some(pair) {{ print("some", pair[0], pair[1]); }}
        }}
    }}
}}
'''


def oracle(a, b, c, d, cap):
    if not 1 <= cap <= 64:
        return "error denominator_cap\n"
    if min(b, d) <= 0:
        return "error endpoint_denominator\n"
    lower, upper = Fraction(a, b), Fraction(c, d)
    if lower > upper:
        return "error reversed_interval\n"
    for q in range(1, cap + 1):
        below = math.floor(q * lower)
        for p in (below, below + 1):
            if lower <= Fraction(p, q) <= upper:
                return f"some {p} {q}\n"
    return "none\n"


def harness(*args):
    return SCARP_HARNESS.format(args=", ".join(map(str, args)))


def validate():
    record = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    require(record["id"] == "scarp-task-bounded-rational-choice", "task identity")
    pin = record["compiler"]
    require(pin["version"] == VERSION and pin["commit"] == COMMIT, "release pin")
    require(record["validation"] == {"status": "pending"}, "validation review gate")
    require(record["license_status"] == "pending_review", "license review gate")
    require(record["reference"].startswith(record["signature"] + " {"), "reference signature")
    validate_learning(record)
    explicit, seen = {}, set()
    for case in record["cases"]:
        name = case["id"]
        require(re.fullmatch(r"[a-z][a-z_0-9]*", name) and name not in explicit, "case identity")
        raw = case["arguments"]
        require(set(raw) == {*FIELDS, "cap"}, f"{name}: argument fields")
        strings = tuple(raw[k] for k in FIELDS)
        require(all(type(s) is str and re.fullmatch(r"-?(0|[1-9][0-9]{0,18})", s) for s in strings), f"{name}: endpoint integer literals")
        endpoints = tuple(map(int, strings))
        require(tuple(map(str, endpoints)) == strings, f"{name}: noncanonical integer literals")
        cap = raw["cap"]
        args = (*endpoints, cap)
        require(type(cap) is int and all(-(2**63) <= x < 2**63 for x in args), f"{name}: exact integer range")
        require(args not in seen and case["harness"] == harness(*args), f"{name}: duplicate or harness")
        expected = {"exit_code": 0, "stdout": oracle(*args), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{name}: oracle")
        explicit[name] = args
        seen.add(args)
    require(len(explicit) == 24, "curated case inventory")
    return record, explicit, seen


def domains():
    # Include every ordered pair of these endpoint encodings, including
    # singular, reversed, and mathematically equal but unreduced endpoints.
    endpoints = tuple(itertools.product(range(-3, 4), range(1, 4)))
    for (a, b), (c, d), cap in itertools.product(endpoints, endpoints, (1, 3, 5)):
        yield a, b, c, d, cap


def replay(compiler, record, explicit, seen):
    require(hashlib.sha256(compiler.read_bytes()).hexdigest() == EXE_SHA256, "compiler SHA-256 mismatch")
    version = subprocess.run([str(compiler), "--version"], check=True, capture_output=True, text=True, timeout=15)
    require(version.stdout.strip() == f"scarp {VERSION}" and not version.stderr, "compiler version mismatch")
    with tempfile.TemporaryDirectory(prefix="rational-choice-") as directory:
        source = Path(directory) / "input.srp"

        def execute(code):
            source.write_bytes(code.encode("utf-8"))
            p = subprocess.run(
                [str(compiler), "exec", "--max-steps", "100000", "--", str(source)],
                cwd=directory, capture_output=True, text=True, encoding="utf-8",
                stdin=subprocess.DEVNULL, timeout=15,
            )
            require(p.returncode == 0 and not p.stderr, f"compiler failed: {p.returncode}: {p.stderr}")
            return p.stdout

        require(execute("print(42);\n") == "42\n", "compiler smoke test")
        reference = record["reference"] + "\n"
        for name, args in explicit.items():
            require(execute(reference + harness(*args)) == oracle(*args), f"{name}: live result")

        generated = [args for args in domains() if args not in seen]
        for offset in range(0, len(generated), CHUNK):
            definitions, calls, output = [], [], []
            for index, args in enumerate(generated[offset:offset + CHUNK], offset):
                name = f"property_{index:04d}"
                marker = "@scarp-property:" + name
                definitions.append(f'funcra {name}() -> unit {{\nprint("{marker}");\n' + harness(*args) + "}\n")
                calls.append(name + "();\n")
                output.append(marker + "\n" + oracle(*args))
            require(execute(reference + "".join(definitions + calls)) == "".join(output), f"properties at {offset}")

        mutants = (
            ("ignore_rounding", "first_feasible_denominator", "if p * b < scaled_lower", "if false"),
            ("exclude_upper_endpoint", "closed_upper_endpoint", "p * d <= c * q", "p * d < c * q"),
            ("exclude_maximum_q", "cap_boundary", "denominator <= cap", "denominator < cap"),
            ("replace_minimum_numerator", "negative_exact_endpoint", "p * b < scaled_lower", "p * b <= scaled_lower"),
        )
        for name, case, old, new in mutants:
            require(reference.count(old) == 1, f"{name}: ambiguous mutation")
            args = explicit[case]
            output = execute(reference.replace(old, new) + harness(*args))
            require(output != oracle(*args), f"{name}: invalid implementation passed")

    print(f"{len(explicit)} curated cases, {len(generated)} exhaustive properties, {len(mutants)} rejected mutants")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="official Windows x64 v0.0.8-alpha.1 scarp.exe")
    args = parser.parse_args()
    record, explicit, seen = validate()
    print(f"{len(explicit)} curated declarations match the independent oracle")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), record, explicit, seen)
