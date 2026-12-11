"""Audit a shortest signed threshold-span candidate on Scarp 0.0.8-alpha.2."""
import argparse
from collections import deque
import hashlib
from itertools import accumulate, product
from pathlib import Path
import random
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from check_individual_batch import read
from check_individual_lookup import MAX, MIN, integer, require
from individual_quality import validate_learning

TASK = "shortest-sum-threshold-span"
DATA = Path(__file__).resolve().parents[1] / "datasets/individual/0.0.8-alpha.2" / (TASK + ".json")
PIN = {
    "version": "0.0.8-alpha.2",
    "commit": "65dd873ef80347ca31b29b2e0e7b3d798337a568",
    "archive_url": "https://github.com/scarp-lang/scarp/releases/download/v0.0.8-alpha.2/"
    "scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
BINARY_SHA256 = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SIGNATURE = (
    "pure funcra shortest_sum_threshold_span(values: list<integer>, threshold: integer)"
    " -> result<tuple<integer, integer, bigint>, string>"
)
ORACLE = "tools/check_shortest_sum_threshold_span.py:shortest"
SYNTAX = ("docs/reference/values.md", "examples/loops.srp")
CAP = 64


def shortest(values, threshold):
    """Compute the minimal (width, start) via an ordered prefix-minimum queue."""
    if len(values) > CAP:
        return "length"
    candidates = deque()
    best = None
    for end, total in enumerate(accumulate(values, initial=0)):
        # Check before enqueuing the current position, excluding empty spans
        # even when threshold is zero or negative.
        while candidates and total - candidates[0][1] >= threshold:
            start, prefix = candidates.popleft()
            key = (end - start, start)
            if best is None or key < best[0]:
                best = (key, (start, end, total - prefix))
        # A later prefix that is at most as large dominates the earlier prefix
        # for every future end: it qualifies whenever the old one does, and is shorter.
        while candidates and candidates[-1][1] >= total:
            candidates.pop()
        candidates.append((end, total))
    return "no_span" if best is None else best[1]


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(values, threshold):
    items = ", ".join(map(literal, values)) or "<integer>"
    return (
        f"bind answer = shortest_sum_threshold_span([list: {items}], {literal(threshold)});\n"
        'match on answer { case Err(e) { print("error", e); }'
        ' case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def output(result):
    return f"error {result}\n" if isinstance(result, str) else "ok {} {} {}\n".format(*result)


def audit(path=DATA):
    data = read(path)
    require(data["format"] == "scarp-individual-task/v1" and data["id"] == f"scarp-task-{TASK}", "task identity")
    require(data["signature"] == SIGNATURE and data["reference"].startswith(SIGNATURE + " {\n"), "typed reference")
    require(data["compiler"] == PIN, "exact compiler pin")
    require(data["intended_use"] == "curated_training_candidate" and data["license_status"] == "pending_review"
            and data["validation"] == {"status": "pending"}, "review gates")
    source = f'https://github.com/scarp-lang/scarp/blob/{PIN["commit"]}/'
    require(data["provenance"] == {
        "kind": "original_generated", "oracle": ORACLE, "syntax_references": [source + name for name in SYNTAX],
    }, "provenance")
    validate_learning(data)
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= CAP, "case count")
    labels, seen = {}, set()
    for case in data["cases"]:
        label = case["id"]
        require(type(label) is str and re.fullmatch("[a-z][a-z_0-9]*", label) and label not in labels, "unique label")
        args = case["arguments"]
        require(type(args) is dict and args.keys() == {"values", "threshold"}, "argument fields")
        require(type(args["values"]) is list and len(args["values"]) <= CAP + 1, "evidence list bounds")
        values, threshold = tuple(map(integer, args["values"])), integer(args["threshold"])
        row = values, threshold
        require(row not in seen and case["harness"] == harness(*row), f"{label}: unique repro")
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == {
            "exit_code": 0, "stdout": output(shortest(*row)), "stderr": "",
        }, f"{label}: independent oracle agreement")
        labels[label] = row
        seen.add(row)
    return data, labels, seen


def systematic():
    for length in range(7):
        for values in product((-2, 0, 3), repeat=length):
            for threshold in range(-4, 7):
                yield values, threshold
    rng = random.Random(517329)
    edges = (MIN, MIN + 1, -1, 0, 1, MAX - 1, MAX)
    for length in (7, 8, 16, 32, 63, 64, 65):
        rows = {(tuple(rng.choice(edges) for _ in range(length)), rng.choice(edges)) for _ in range(24)}
        yield from sorted(rows)


MUTANTS = (
    ("strict_threshold", "equality", "sum >= target", "sum > target"),
    ("omits_last_window", "last_single", "if end == size", "if end >= size - 1"),
    ("wrong_start", "last_single", "Ok((start, end, sum))", "Ok((0, end, sum))"),
    ("inclusive_end", "equality", "Ok((start, end, sum))", "Ok((start, end - 1, sum))"),
    ("zero_padded_length", "whole_span", "while width <= size", "while width < size"),
    ("dropped_outgoing", "sliding_negative", "sum - bigint_from_integer(values[start])", "sum"),
    ("reject_cap", "cap_last", "if size > 64", "if size > 63"),
    ("accept_over_cap", "over_cap", "if size > 64", "if size > 65"),
    ("wrong_sum", "overflow_sum", "Ok((start, end, sum))", "Ok((start, end, target))"),
    ("wrong_start_initialization", "earliest_tie", "var start = 0;", "var start = 1;"),
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_artifacts(binary, archive):
    require(digest(archive) == PIN["archive_sha256"], "official archive digest")
    require(digest(binary) == BINARY_SHA256, "official executable digest")
    with tarfile.open(archive, mode="r:gz") as package:
        members = [entry for entry in package.getmembers() if entry.isfile() and entry.name.rsplit("/", 1)[-1] == "scarp"]
        require(len(members) == 1, "unique compiler member")
        with package.extractfile(members[0]) as member:
            require(hashlib.file_digest(member, "sha256").hexdigest() == BINARY_SHA256, "compiler archive member digest")
    version = subprocess.run([str(binary), "--version"], check=True, capture_output=True, timeout=10)
    require(version.stdout == b"scarp 0.0.8-alpha.2\n" and not version.stderr, "official compiler version")


def replay(binary, archive, data, labels, seen):
    verify_artifacts(binary, archive)
    rows = [row for row in systematic() if row not in seen]
    require(len(rows) == len(set(rows)), "unique systematic cases")
    reference = data["reference"].rstrip() + "\n"
    with TemporaryDirectory(prefix="scarp-shortest-sum-threshold-span-") as folder:
        source = Path(folder) / "task.srp"

        def run(text, *, batch=False):
            source.write_text(text, encoding="utf-8", newline="\n")
            commands = (("verify", "--", str(source)),
                        ("exec", *(("--max-steps", "4000000") if batch else ()), "--", str(source)))
            for command in commands:
                proc = subprocess.run([str(binary), *command], cwd=folder, stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=25)
                require(proc.returncode == 0 and proc.stderr == b"",
                        f"{command[0]} failed: {proc.returncode} {proc.stderr.decode(errors='replace')}")
                if command[0] == "verify":
                    require(proc.stdout == b"", "unexpected verify output")
            return proc.stdout.decode("utf-8")

        for label, row in labels.items():
            require(run(reference + harness(*row)) == output(shortest(*row)), f"curated mismatch: {label}")
        for start in range(0, len(rows), 24):
            sources, calls, oracle = [], [], []
            for index, row in enumerate(rows[start:start + 24], start):
                case = f"case_{index}"
                sources.append(f'funcra {case}() -> unit {{\nprint("@{case}");\n{harness(*row)}}}\n')
                calls.append(f"{case}();\n")
                oracle.append(f"@{case}\n{output(shortest(*row))}")
            require(run(reference + "".join(sources + calls), batch=True) == "".join(oracle),
                    f"systematic batch {start}")
        for name, label, before, after in MUTANTS:
            require(reference.count(before) == 1, f"ambiguous mutation: {name}")
            row = labels[label]
            require(run(reference.replace(before, after, 1) + harness(*row)) != output(shortest(*row)),
                    f"compiling mutant survived: {name}")
    print(f"{len(labels)} curated, {len(rows)} systematic verify/exec cases, {len(MUTANTS)} compiling wrong-output mutants")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if bool(args.compiler) != bool(args.archive):
        parser.error("--compiler and --archive must be supplied together")
    validated = audit()
    print(f"{len(validated[1])} curated records passed schema and oracle audit")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), args.archive.resolve(strict=True), *validated)
