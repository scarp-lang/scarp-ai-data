#!/usr/bin/env python3
"""Qualify the weighted L1 interval against the pinned Linux compiler."""
import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "datasets/individual/0.0.8-alpha.2/weighted-l1-minimizers.json"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
VERSION = "0.0.8-alpha.2"
STEM = f"scarp-{VERSION}-x86_64-unknown-linux-gnu"
URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{STEM}.tar.gz"
DIGEST = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
MIN, MAX = -(1 << 63), (1 << 63) - 1
FORMAT = {"version": VERSION, "commit": COMMIT, "archive_url": URL, "archive_sha256": DIGEST}


def cost(xs, ws, x):
    return sum(w * abs(x - y) for y, w in zip(xs, ws))


def output(xs, ws):
    if len(xs) != len(ws):
        return "error shape\n"
    if len(xs) > 64:
        return "error length\n"
    if any(w < 0 for w in ws):
        return "error negative_weight\n"
    if not any(ws):
        return "error zero_weight\n"
    lo, hi = min(xs), max(xs)
    support = sorted(set(xs))
    # Linear interpolation between adjacent distinct coordinates ensures the
    # extrema of the minimizing interval are attained at support points.
    # Small rows enumerate every integer to check that equivalence directly.
    scores = [(cost(xs, ws, x), x) for x in support]
    best = min(v for v, _ in scores)
    winners = [x for v, x in scores if v == best]
    lower, upper = winners[0], winners[-1]
    if hi - lo <= 30:
        brute = [x for x in range(lo, hi + 1) if cost(xs, ws, x) == best]
        if brute != list(range(lower, upper + 1)):
            raise ValueError("integer enumeration does not match support endpoints")
    return f"ok {lower} {upper} {best}\n"


def source_list(values):
    if not values:
        return "[list: <integer>]"
    return "[list: " + ", ".join(map(str, values)) + "]"


def harness(xs, ws):
    x_src, w_src = map(source_list, (xs, ws))
    return (
        f"{{\nbind positions = {x_src};\nbind weights = {w_src};\n"
        "bind ans = weighted_l1(positions, weights);\n"
        f"assert(positions == {x_src});\nassert(weights == {w_src});\n"
        'match on ans { case Err(e) { print("error", e); } '
        'case Ok(v) { print("ok", v[0], v[1], bigint_to_text(v[2])); } }\n}\n'
    )


CASES = {
    "empty": ([], []),
    "empty_mismatch": ([], [0]),
    "mismatch_with_invalid_weight": ([0], [-1, 2]),
    "too_many": ([0] * 65, [0] * 65),
    "too_many_with_negative": ([0] * 65, [-1] + [0] * 64),
    "mismatch_before_length": ([0] * 65, [0] * 66),
    "negative": ([1, 2], [1, -1]),
    "zero_mass": ([1, 2], [0, 0]),
    "one": ([5], [3]),
    "single_positive": ([1, 2, 3], [0, 3, 0]),
    "even_gap": ([-10, 10], [2, 2]),
    "zero_inside_gap": ([-10, 0, 10], [2, 0, 2]),
    "reversed": ([10, -10], [2, 2]),
    "weighted_left": ([-5, 8], [3, 1]),
    "weighted_right": ([-5, 8], [1, 3]),
    "duplicate_dominant": ([7, -9, 7, 2], [2, 3, 2, 0]),
    "duplicate_half": ([6, 0, 0], [4, 2, 2]),
    "all_same": ([-3, -3, -3], [0, 1, 2]),
    "all_positive": ([4, 5, 8], [5, 3, 1]),
    "all_negative": ([-19, -10, -5], [1, 1, 1]),
    "wide_exact_cost": ([MIN, MAX], [MAX, MAX]),
    "wide_beyond_i128": ([MIN, MAX, MIN, MAX], [MAX] * 4),
    "wide_uneven": ([MIN, MAX], [MAX, MAX - 1]),
    "wide_zero_weights": ([MAX, 0, MIN], [0, MAX, 0]),
    "max_allowed": (list(range(64))[::-1], [MAX] * 64),
}


def build_rows():
    return [
        {"id": name, "arguments": {"positions": list(map(str, xs)), "weights": list(map(str, ws))},
         "harness": harness(xs, ws),
         "expected": {"exit_code": 0, "stdout": output(xs, ws), "stderr": ""}}
        for name, (xs, ws) in CASES.items()
    ]


def systematic_inputs():
    paired = tuple(product((-2, 0, 2), (0, 1, 2)))
    seen = set()
    for n in range(4):
        for row in product(paired, repeat=n):
            xs = tuple(x for x, _ in row)
            ws = tuple(w for _, w in row)
            seen.add((xs, ws))
    rng = random.Random(704291)
    for n in range(1, 13):
        for _ in range(20):
            xs = tuple(rng.choice((MIN, MAX, rng.randint(-7, 7))) for _ in range(n))
            ws = tuple(rng.choice((0, 1, 2, MAX)) for _ in range(n))
            seen.add((xs, ws))
    curated = {(tuple(xs), tuple(ws)) for xs, ws in CASES.values()}
    return sorted(seen - curated)


def unpack(archive, temporary):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("compiler archive digest mismatch")
    binary = temporary / "scarp"
    with tarfile.open(archive, "r:gz") as bundle:
        info = bundle.extractfile(f"{STEM}/BUILD-INFO.txt")
        member = bundle.extractfile(f"{STEM}/scarp")
        if info is None or member is None:
            raise ValueError("missing pinned compiler files")
        build_info = info.read().decode().splitlines()
        if f"commit={COMMIT}" not in build_info:
            raise ValueError("compiler commit mismatch")
        binary.write_bytes(member.read())
    binary.chmod(0o700)
    actual = subprocess.run([binary, "--version"], capture_output=True, timeout=15, check=True)
    if actual.stdout.decode().strip() != f"scarp {VERSION}" or actual.stderr:
        raise ValueError("compiler version mismatch")
    return binary


def invoke(binary, mode, source):
    return subprocess.run([binary, mode, source], capture_output=True, text=True, timeout=20)


def verify_batch(binary, source, reference, cases):
    source.write_text(reference + "\n" + "".join(harness(xs, ws) for xs, ws in cases), encoding="utf-8")
    checked = invoke(binary, "verify", source)
    if checked.returncode or checked.stdout or checked.stderr:
        raise ValueError(f"compiler verify failed: {checked.stderr}")
    actual = invoke(binary, "exec", source)
    if actual.returncode or actual.stderr:
        raise ValueError(f"compiler exec failed: {actual.stderr}")
    return actual.stdout


MUTANTS = (
    (">= total and xs[i] < lower", "> total and xs[i] < lower"),
    ("> total and xs[i] < upper", ">= total and xs[i] < upper"),
    ("xs[j] <= xs[i]", "xs[j] < xs[i]"),
    ("if n > 64", "if n >= 64"),
    ("if ws[i] < 0", "if ws[i] <= 0"),
    ("ws[i]) * bigint_abs(delta)", "ws[i]) + bigint_abs(delta)"),
    ("Ok((lower, upper, cost))", "Ok((upper, lower, cost))"),
    ('Err("zero_weight")', 'Err("shape")'),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--archive", type=Path)
    inputs.add_argument("--download", action="store_true")
    parser.add_argument("--systematic", action="store_true")
    args = parser.parse_args()
    record = json.loads(RECORD.read_text())
    if record["compiler"] != FORMAT or record["cases"] != build_rows():
        raise ValueError("record metadata or curated outputs differ from executable oracle")
    curated = list(CASES.values())
    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        archive = args.archive or temp / "compiler.tar.gz"
        if args.download:
            with urlopen(URL, timeout=30) as response:
                contents = response.read(4_000_001)
            if len(contents) > 4_000_000:
                raise ValueError("compiler download too large")
            archive.write_bytes(contents)
        binary = unpack(archive, temp)
        reference = record["reference"]
        source = temp / "task.srp"
        known = "".join(output(xs, ws) for xs, ws in curated)
        if verify_batch(binary, source, reference, curated) != known:
            raise ValueError("curated compiler outputs differ")
        detected = 0
        for old, new in MUTANTS:
            if reference.count(old) != 1:
                raise ValueError(f"bad mutation selector: {old}")
            changed = reference.replace(old, new)
            if verify_batch(binary, source, changed, curated) == known:
                raise ValueError(f"behavioral mutant survived: {old}")
            detected += 1
        remaining = systematic_inputs() if args.systematic else []
        for start in range(0, len(remaining), 24):
            batch = remaining[start:start + 24]
            actual = verify_batch(binary, source, reference, batch)
            if actual != "".join(output(xs, ws) for xs, ws in batch):
                raise ValueError(f"systematic mismatch starting at row {start}")
    print(f"Compiler {VERSION} {COMMIT}; archive SHA-256 {DIGEST}")
    print(f"Passed {len(curated)} curated and {len(remaining)} systematic compiler cases; "
          f"{detected} compiling mutants detected.")


if __name__ == "__main__":
    main()
