#!/usr/bin/env python3
"""Qualify a bounded endpoint ramp against the exact published Scarp compiler."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import random
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
TARGET = "x86_64-unknown-linux-gnu"
STEM = f"scarp-{VERSION}-{TARGET}"
URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{STEM}.tar.gz"
DIGEST = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
COMPILER = dict(version=VERSION, commit=COMMIT, archive_url=URL, archive_sha256=DIGEST)
RECORD = ROOT / "datasets/individual" / VERSION / "widest-nondecreasing-endpoints.json"
MIN_I64, MAX_I64 = -(1 << 63), (1 << 63) - 1
MUTANTS = {
    "strict_endpoint": ("if xs[left] > xs[right]", "if xs[left] >= xs[right]"),
    "prefix_highs": ("elif xs[index] <", "elif xs[index] >"),
    "latest_tie": ("and left < best_left", "and left > best_left"),
    "inclusive_width": ("bind width = right - left;", "bind width = right - left + 1;"),
    "forward_right_sweep": ("bind right = count - 1 - offset;", "bind right = offset;"),
    "ignores_adjacent": ("if left < right {", "if left < right - 1 {"),
    "short_cap": ("if count > 64", "if count > 63"),
    "wide_cap": ("if count > 64", "if count > 65"),
}


def oracle(xs):
    """Enumerate every admissible pair; does not use a stack or record lows."""
    if len(xs) > 64:
        return "error length\n"
    pairs = ((right - left, -left, right)
             for left in range(len(xs))
             for right in range(left + 1, len(xs))
             if xs[left] <= xs[right])
    width, negative_left, right = max(pairs, default=(0, 1, -1))
    return f"ok {-negative_left} {right} {width}\n"


def list_literal(xs):
    if not xs:
        return "[list: <integer>]"
    return "[list: " + ", ".join(str(value) for value in xs) + "]"


def harness(xs, suffix=""):
    literal = list_literal(xs)
    source, answer = f"source{suffix}", f"answer{suffix}"
    return (
        f"bind {source} = {literal};\n"
        f"bind {answer} = widest_nondecreasing_endpoints({source});\n"
        f"assert({source} == {literal});\n"
        f'match on {answer} {{ case Err(e) {{ print("error", e); }} '
        'case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def curated():
    return {
        "empty": [],
        "singleton": [3],
        "ascending_adjacent": [4, 5],
        "equal_adjacent": [1, 1],
        "descending_adjacent": [5, 4],
        "descending_run": [6, 5, 4, 3, 2, 1],
        "earliest_equal_width": [3, 1, 3, 1],
        "all_equal_negative": [-2, -2, -2, -2],
        "unconstrained_interior": [0, 9, -4, 0],
        "late_prefix_low": [6, 0, 8, 2, 1, 5],
        "late_right_optimum": [10, 3, 0, 1, 2, 9],
        "deep_candidate_stack": [9, 8, 7, 6, 5, 4, 7],
        "prefix_low_duplicates": [8, 1, 1, 1, -3, 1],
        "discard_right_suffix": [4, 2, 5, 3, 0],
        "small_pair_only": [10, 8, 9, 3, 2, 1],
        "negative_values": [-7, -9, -4, -8, -7],
        "int64_equal_min": [MIN_I64, MAX_I64, MIN_I64],
        "int64_equal_max": [MAX_I64, MIN_I64, MAX_I64],
        "int64_ascending": [MIN_I64, MAX_I64],
        "int64_descending": [MAX_I64, MIN_I64],
        "limit_valid_all_equal": [0] * 64,
        "limit_valid_descending": list(range(64, 0, -1)),
        "limit_invalid_65": list(range(65)),
        "invalid_length_int64": [MIN_I64, MAX_I64] * 40,
    }


def recorded_cases(data):
    if data.get("compiler") != COMPILER:
        raise ValueError("compiler coordinates changed")
    if data.get("license_status") != "pending_review" or data.get("validation") != {"status": "pending"}:
        raise ValueError("candidate review gates changed")
    cases = data["cases"]
    wanted = curated()
    if len(cases) != len(wanted) or {case["id"] for case in cases} != set(wanted):
        raise ValueError("curated case coverage changed")
    for row in cases:
        xs = wanted[row["id"]]
        if row["arguments"] != {"xs": xs} or row["harness"] != harness(xs):
            raise ValueError(f"arguments or harness drift: {row['id']}")
        if row["expected"] != dict(exit_code=0, stdout=oracle(xs), stderr=""):
            raise ValueError(f"oracle mismatch: {row['id']}")
    return [row["arguments"]["xs"] for row in cases]


def systematic():
    seen = {tuple(values) for values in curated().values()}
    rng = random.Random(0x53435204)
    extra = [tuple(xs) for length in range(8) for xs in product((-1, 0, 1), repeat=length)]
    extra.extend(
        tuple(rng.choice((MIN_I64, MAX_I64, -4, 0, 4)) for _ in range(length))
        for length in range(8, 67)
        for _ in range(5)
    )
    for values in extra:
        if values not in seen:
            seen.add(values)
            yield list(values)


def mutated(reference, name):
    old, new = MUTANTS[name]
    if reference.count(old) != 1:
        raise ValueError(f"non-unique mutation anchor: {name}")
    return reference.replace(old, new)


def install_compiler(archive, directory):
    if sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("release archive SHA-256 mismatch")
    executable = directory / "scarp"
    with tarfile.open(archive, "r:gz") as package:
        info = package.getmember(f"{STEM}/BUILD-INFO.txt")
        binary = package.getmember(f"{STEM}/scarp")
        if not info.isfile() or not binary.isfile():
            raise ValueError("release fields must be regular files")
        values = dict(line.split("=", 1) for line in package.extractfile(info).read().decode().splitlines())
        expected = dict(version=VERSION, commit=COMMIT, target=TARGET, working_tree="clean")
        if any(values.get(key) != value for key, value in expected.items()):
            raise ValueError("BUILD-INFO did not identify the pinned release")
        with executable.open("wb") as stream:
            shutil.copyfileobj(package.extractfile(binary), stream)
    executable.chmod(0o700)
    actual = subprocess.run([executable, "--version"], capture_output=True, timeout=10, check=True)
    if actual.stdout != f"scarp {VERSION}\n".encode() or actual.stderr:
        raise ValueError("compiler version output mismatch")
    return executable


def download(archive):
    with urlopen(URL, timeout=25) as response, archive.open("wb") as output:
        data = response.read(10_000_001)
        if len(data) > 10_000_000:
            raise ValueError("unexpectedly large compiler download")
        output.write(data)


def run_program(compiler, source_path, reference, inputs):
    source_path.write_text(reference + "\n" + "".join(
        harness(xs, str(index)) for index, xs in enumerate(inputs)), encoding="utf-8")
    for mode in ("verify", "exec"):
        observed = subprocess.run([compiler, mode, source_path], capture_output=True, timeout=15)
        if observed.returncode or observed.stderr or (mode == "verify" and observed.stdout):
            raise ValueError(
                f"{mode} failed for {source_path.name}, exit {observed.returncode}: "
                f"{observed.stdout!r} {observed.stderr!r}"
            )
    return observed.stdout.decode("utf-8")


def batches(inputs):
    small = []
    for xs in inputs:
        if len(xs) > 30:
            if small:
                yield small
                small = []
            yield [xs]
        else:
            small.append(xs)
            if len(small) == 24:
                yield small
                small = []
    if small:
        yield small


def check_reference(compiler, source_path, reference, inputs):
    for group in batches(inputs):
        expected = [oracle(xs) for xs in group]
        output = run_program(compiler, source_path, reference, group).splitlines(keepends=True)
        if len(output) != len(group):
            raise AssertionError("unexpected number of output lines")
        for xs, got, want in zip(group, output, expected):
            if got != want:
                raise AssertionError(f"{xs!r}: got {got!r}, expected {want!r}")


def check_mutants(compiler, source_path, reference, inputs):
    for name in MUTANTS:
        altered = mutated(reference, name)
        # Mutants must both compile and execute: failure by diagnostic does
        # not establish that the oracle distinguishes incorrect behavior.
        changed = False
        for group in batches(inputs):
            output = run_program(compiler, source_path, altered, group)
            changed |= output != "".join(map(oracle, group))
        if not changed:
            raise AssertionError(f"mutant survived curated cases: {name}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path)
    source.add_argument("--download", action="store_true")
    cli.add_argument("--systematic", action="store_true")
    args = cli.parse_args()
    data = json.loads(RECORD.read_text(encoding="utf-8"))
    cases = recorded_cases(data)
    additional = list(systematic()) if args.systematic else []
    with TemporaryDirectory() as directory:
        work = Path(directory)
        archive = args.archive or work / f"{STEM}.tar.gz"
        if args.download:
            download(archive)
        compiler = install_compiler(archive, work)
        fixture = work / "replay.srp"
        check_reference(compiler, fixture, data["reference"], cases + additional)
        check_mutants(compiler, fixture, data["reference"], cases)
    print(f"Compiler {VERSION} {COMMIT}; archive SHA-256 {DIGEST}")
    print(f"Passed {len(cases)} curated and {len(additional)} additional actual compiler rows; "
          f"{len(MUTANTS)} compiling behavioral mutants detected.")


if __name__ == "__main__":
    main()
