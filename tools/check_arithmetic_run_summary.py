"""Verify the bounded exact arithmetic-run candidate against Scarp alpha.2."""
import argparse
import hashlib
from itertools import product
from pathlib import Path
import random
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from check_individual_batch import DATA_DIR, read
from check_individual_lookup import MAX, MIN, integer, require
from individual_quality import validate_learning

TASK = "arithmetic-run-summary"
DATA = DATA_DIR.parent / "0.0.8-alpha.2" / (TASK + ".json")
PIN = {
    "version": "0.0.8-alpha.2",
    "commit": "65dd873ef80347ca31b29b2e0e7b3d798337a568",
    "archive_url": (
        "https://github.com/scarp-lang/scarp/releases/download/v0.0.8-alpha.2/"
        "scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz"
    ),
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
BINARY_DIGEST = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SIGNATURE = (
    "pure funcra arithmetic_run_summary(values: list<integer>)"
    " -> result<tuple<integer, integer, integer>, string>"
)
SYNTAX = ("docs/reference/values.md", "examples/loops.srp")


def optimum(row):
    """Search widest interval first; classify its points by exact collinearity."""
    if len(row) > 64:
        return "length"
    if not row:
        return (0, 0, 1)
    for size in range(len(row), 0, -1):
        span = size - 1
        starts = []
        for left in range(len(row) - span):
            right = left + span
            rise = row[right] - row[left]
            if all(
                (row[k] - row[left]) * span == rise * (k - left)
                for k in range(left + 1, right)
            ):
                starts.append(left)
        if starts:
            return (size, starts[0], len(starts))
    raise AssertionError("every singleton is collinear")


def stdout(value):
    if isinstance(value, str):
        return f"error {value}\n"
    length, start, ties = value
    return f"ok {length} {start} {ties}\n"


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(row):
    items = ", ".join(map(literal, row))
    collection = f"[list: {items}]" if items else "[list: <integer>]"
    return (
        f"bind answer = arithmetic_run_summary({collection});\n"
        'match on answer { case Err(e) { print("error", e); }'
        ' case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def provenance():
    base = f'https://github.com/scarp-lang/scarp/blob/{PIN["commit"]}/'
    return {
        "kind": "original_generated",
        "oracle": "tools/check_arithmetic_run_summary.py:optimum",
        "syntax_references": [base + name for name in SYNTAX],
    }


def audit(path=DATA):
    data = read(path)
    require(
        data["format"] == "scarp-individual-task/v1" and data["id"] == f"scarp-task-{TASK}",
        "task identity",
    )
    require(
        data["signature"] == SIGNATURE and data["reference"].startswith(SIGNATURE + " {\n"),
        "typed reference",
    )
    require(data["compiler"] == PIN, "official compiler pin")
    require(
        data["intended_use"] == "curated_training_candidate"
        and data["license_status"] == "pending_review"
        and data["validation"] == {"status": "pending"},
        "pending review gates",
    )
    require(data["provenance"] == provenance(), "pinned provenance")
    validate_learning(data)
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= 64, "curated case count")
    rows, seen = {}, set()
    for case in data["cases"]:
        label = case["id"]
        require(
            type(label) is str and re.fullmatch("[a-z][a-z_0-9]*", label) and label not in rows,
            "case identity",
        )
        args = case["arguments"]
        require(
            type(args) is dict and args.keys() == {"values"}
            and type(args["values"]) is list and len(args["values"]) <= 65,
            "argument layout",
        )
        row = tuple(map(integer, args["values"]))
        require(row not in seen and case["harness"] == harness(row), f"{label}: unique reproducible harness")
        require(
            type(case["expected"]["exit_code"]) is int and case["expected"] == {
                "exit_code": 0, "stdout": stdout(optimum(row)), "stderr": "",
            },
            f"{label}: oracle agreement",
        )
        rows[label] = row
        seen.add(row)
    return data, rows, seen


def sample_domain():
    """Exhaust short words; also exercise constructed runs at the resource cap."""
    rows = set()
    for alphabet, limit in (((-1, 0, 1), 8), ((MIN, MIN + 1, -1, 0, 1, MAX - 1, MAX), 4)):
        for n in range(limit + 1):
            for row in product(alphabet, repeat=n):
                if row not in rows:
                    rows.add(row)
                    yield row
    rng = random.Random(1729)
    for n in (9, 16, 32, 63, 64, 65):
        for trial in range(18):
            row = [rng.choice((MIN, 0, MAX, rng.randrange(MIN, MAX + 1))) for _ in range(n)]
            # Deliberate long equal-difference runs. Include decreasing, increasing
            # and flat ones, as independent random inputs rarely contain any.
            left = rng.randrange(n - 2)
            right = rng.randrange(left + 3, n + 1)
            slope = rng.choice((-100, -1, 0, 1, 100))
            intercept = rng.randrange(-10000, 10001)
            row[left:right] = [intercept + slope * j for j in range(right - left)]
            if trial % 2:
                row.reverse()
            assert tuple(row) not in rows
            yield tuple(row)
            rows.add(tuple(row))


MUTANTS = (
    ("reject_length_64", "length_64_constant", "if n > 64", "if n >= 64"),
    ("accept_length_65", "length_65_constant", "if n > 64", "if n > 65"),
    ("omit_empty_window", "empty", "::Ok((0, 0, 1));", "::Ok((0, 0, 0));"),
    ("lose_singleton", "only_min", "::Ok((1, 0, 1));", "::Ok((0, 0, 1));"),
    ("miss_overlap", "overlap_bridge", "run_start = i - 1;", "run_start = i;"),
    ("choose_latest", "two_equal_maxima", "ties += 1;", "ties += 1; best_start = run_start;"),
    ("accumulate_old_ties", "erase_old_ties", "ties = 1;", "ties += 1;"),
    ("ignore_change", "monotone_not_arithmetic", "delta != prior_delta", "delta == prior_delta"),
    (
        "reduce_to_32_bit_before_diff", "false_join_if_truncated",
        "bind delta = current - previous;", "bind delta = (current - previous) % bigint_from_integer(4294967296);",
    ),
)


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_artifacts(binary, archive):
    with archive.open("rb") as stream:
        require(digest(stream) == PIN["archive_sha256"], "release archive digest")
    with tarfile.open(archive, "r:gz") as package:
        prefix = "scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu/"
        for name in ("scarp", "BUILD-INFO.txt"):
            members = [m for m in package.getmembers() if m.name == prefix + name and m.isfile()]
            require(len(members) == 1, f"unique package member: {name}")
            with package.extractfile(members[0]) as stream:
                if name == "scarp":
                    require(digest(stream) == BINARY_DIGEST, "archive compiler member digest")
                else:
                    fields = dict(line.split("=", 1) for line in stream.read().decode().splitlines())
                    require(
                        fields.get("commit") == PIN["commit"] and fields.get("version") == PIN["version"]
                        and fields.get("working_tree") == "clean"
                        and fields.get("target") == "x86_64-unknown-linux-gnu",
                        "archive provenance",
                    )
    with binary.open("rb") as stream:
        require(digest(stream) == BINARY_DIGEST, "official executable identity")
    info = subprocess.run([str(binary), "--version"], check=True, capture_output=True, timeout=10)
    require(info.stdout == f'scarp {PIN["version"]}\n'.encode() and not info.stderr, "official version")


def replay(binary, archive, data, labels, seen):
    verify_artifacts(binary, archive)
    rows = [row for row in sample_domain() if row not in seen]
    require(len(rows) == len(set(rows)), "systematic inputs must be unique")
    reference = data["reference"] + "\n"
    with TemporaryDirectory(prefix="scarp-arithmetic-run-") as work:
        source = Path(work) / "case.srp"

        def run(contents, *, batched=False):
            source.write_text(contents, encoding="utf-8", newline="\n")
            result = subprocess.run(
                [str(binary), "exec", *(["--max-steps", "4000000"] if batched else []), "--", str(source)],
                cwd=work, stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
            )
            require(
                result.returncode == 0 and result.stderr == b"",
                f"CLI failure: {result.returncode} {result.stderr!r}",
            )
            return result.stdout.decode()

        for label, row in labels.items():
            require(run(reference + harness(row)) == stdout(optimum(row)), f"{label}: CLI mismatch")
        for offset in range(0, len(rows), 32):
            definitions, calls, oracle = [], [], []
            for ordinal, row in enumerate(rows[offset:offset + 32], offset):
                name = f"case_{ordinal}"
                definitions.append(f'funcra {name}() -> unit {{\nprint("@{name}");\n{harness(row)}}}\n')
                calls.append(f"{name}();\n")
                oracle.append(f"@{name}\n{stdout(optimum(row))}")
            require(
                run(reference + "".join(definitions + calls), batched=True) == "".join(oracle),
                f"CLI systematic batch {offset}",
            )
        for name, label, before, after in MUTANTS:
            require(reference.count(before) == 1, f"{name}: ambiguous mutation")
            row = labels[label]
            require(
                run(reference.replace(before, after, 1) + harness(row)) != stdout(optimum(row)),
                f"{name} survived",
            )
    print(f"{len(labels)} curated, {len(rows)} systematic, {len(MUTANTS)} compilable mutants rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if bool(args.compiler) != bool(args.archive):
        parser.error("supply both the compiler and its official archive for executable validation")
    verified = audit()
    print(f"{len(verified[1])} curated records checked")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), args.archive.resolve(strict=True), *verified)
