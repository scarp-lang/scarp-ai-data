"""Qualify the version-pinned optimal merge cost task (stdlib only)."""
import argparse
from functools import lru_cache
import hashlib
from heapq import heapify, heappop, heappush
from itertools import product
from pathlib import Path
import random
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import urllib.request

from check_individual_batch import read
from check_individual_lookup import MAX, MIN, integer, require
from individual_quality import validate_learning

VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
TARGET = "x86_64-unknown-linux-gnu"
STEM = f"scarp-{VERSION}-{TARGET}"
ARCHIVE = f"{STEM}.tar.gz"
SHA256 = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
PIN = {
    "version": VERSION,
    "commit": COMMIT,
    "archive_url": f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}",
    "archive_sha256": SHA256,
}
PATH = Path(__file__).resolve().parents[1] / f"datasets/individual/{VERSION}/optimal-merge-cost.json"
SIGNATURE = "pure funcra optimal_merge_cost(lengths: list<integer>) -> result<bigint, string>"
SOURCES = ("examples/bigint_arithmetic.srp", "examples/persistent_list_updates.srp")
ORACLE = "tools/check_optimal_merge_cost.py:optimum"
READ_LIMIT = 8 * 1024 * 1024


@lru_cache(maxsize=16384)
def exhaustive_optimum(state):
    """Try every pair at every stage; cache by multiset, not greedy order."""
    if len(state) < 2:
        return 0
    best = None
    for a in range(len(state)):
        for b in range(a + 1, len(state)):
            merged = state[a] + state[b]
            tail = state[:a] + state[a + 1:b] + state[b + 1:]
            cost = merged + exhaustive_optimum(tuple(sorted((*tail, merged))))
            best = cost if best is None else min(best, cost)
    return best


def heap_optimum(row):
    """Independent implementation of the greedy rule for larger cases."""
    queue = list(row)
    heapify(queue)
    total = 0
    while len(queue) > 1:
        merged = heappop(queue) + heappop(queue)
        total += merged
        heappush(queue, merged)
    return total


def optimum(row):
    if len(row) > 64:
        return "length"
    if any(x < 0 for x in row):
        return "negative_length"
    if len(row) <= 7:
        return exhaustive_optimum(tuple(sorted(row)))
    return heap_optimum(row)


def format_expected(row):
    value = optimum(row)
    return f"error {value}\n" if isinstance(value, str) else f"ok {value}\n"


def harness(row, index=0):
    items = ", ".join("(-9223372036854775807 - 1)" if x == MIN else str(x) for x in row)
    literal = f"[list: {items or '<integer>'}]"
    return (
        f"bind merge_input_{index} = {literal};\n"
        f"bind merge_output_{index} = optimal_merge_cost(merge_input_{index});\n"
        f"assert(merge_input_{index} == {literal});\n"
        f'match on merge_output_{index} {{ case Err(e) {{ print("error", e); }}'
        ' case Ok(v) { print("ok", v); } }\n'
    )


def audit(path=PATH):
    data = read(path)
    require(data["format"] == "scarp-individual-task/v1", "format")
    require(data["id"] == "scarp-task-optimal-merge-cost", "identity")
    require(data["signature"] == SIGNATURE and SIGNATURE + " {\n" in data["reference"], "signature")
    require(data["compiler"] == PIN, "official alpha.2 compiler pin")
    require(data["provenance"] == {
        "kind": "original_generated", "oracle": ORACLE,
        "syntax_references": [f"https://github.com/scarp-lang/scarp/blob/{COMMIT}/{name}" for name in SOURCES],
    }, "source references")
    require(data["intended_use"] == "curated_training_candidate", "split")
    require(data["license_status"] == "pending_review" and data["validation"] == {"status": "pending"}, "review gates")
    validate_learning(data)
    rows = {}
    seen = set()
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= 64, "case count")
    for case in data["cases"]:
        label = case["id"]
        require(type(label) is str and re.fullmatch("[a-z][a-z_0-9]*", label) and label not in rows, "case id")
        args = case["arguments"]
        require(type(args) is dict and set(args) == {"lengths"}, "argument keys")
        require(type(args["lengths"]) is list and len(args["lengths"]) <= 65, "input corpus bound")
        row = tuple(map(integer, args["lengths"]))
        require(row not in seen, "duplicate arguments")
        seen.add(row)
        require(case["harness"] == harness(row), f"{label}: harness")
        expected = {"exit_code": 0, "stdout": format_expected(row), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{label}: oracle mismatch")
        rows[label] = row
    require(rows.get("empty") == () and rows.get("negative_single") == (-1,), "base and invalid boundaries")
    require(rows.get("double_max") == (MAX, MAX), "overflow boundary")
    require(len(rows.get("cap_reverse", ())) == 64 and len(rows.get("length_precedence", ())) == 65, "length boundaries")
    return data, rows


def generated_rows():
    for n in range(8):
        yield from product(range(3), repeat=n)
    rng = random.Random(11082026)
    for n in (2, 3, 6, 7, 8, 17, 32, 63, 64):
        for _ in range(12):
            yield tuple(rng.choice((0, 1, MAX, MAX - 1, rng.randrange(MAX))) for _ in range(n))


MUTANTS = (
    ("reject_empty", "empty", "if n > 64", "if n == 0 or n > 64"),
    ("reject_zero", "zero_single", "if lengths[i] < 0", "if lengths[i] <= 0"),
    ("allow_negative_one", "negative_single", "if lengths[i] < 0", "if lengths[i] < -1"),
    ("reject_cap", "cap_reverse", "if n > 64", "if n >= 64"),
    ("allow_over_cap", "above_cap", "if n > 64", "if n > 65"),
    ("choose_largest", "smalls_behind_large", "weights[i] < weights[best]", "weights[i] > weights[best]"),
    ("drop_accumulation", "three_equal", "paid += sum;", "paid = sum;"),
    ("skip_last_merge", "double_max", "while list_len(live) > 1", "while list_len(live) > 2"),
)


def verified_binary(archive, target):
    require(archive.stat().st_size <= READ_LIMIT, "archive size cap")
    require(hashlib.sha256(archive.read_bytes()).hexdigest() == SHA256, "archive checksum")
    # Do not extract arbitrary archive paths/members.
    with tarfile.open(archive, "r:gz") as package:
        bundle = {}
        for name, cap in (("BUILD-INFO.txt", 4096), ("scarp", READ_LIMIT)):
            member = package.getmember(f"{STEM}/{name}")
            require(member.isfile() and 0 < member.size <= cap, f"invalid {name}")
            with package.extractfile(member) as stream:
                bundle[name] = stream.read(cap + 1)
            require(len(bundle[name]) == member.size, f"short {name}")
    fields = dict(line.split("=", 1) for line in bundle["BUILD-INFO.txt"].decode("utf-8").splitlines())
    require(all(fields.get(k) == v for k, v in {
        "version": VERSION, "target": TARGET, "commit": COMMIT, "working_tree": "clean"
    }.items()), "build info pin")
    binary = target / "scarp"
    binary.write_bytes(bundle["scarp"])
    binary.chmod(0o700)
    require(subprocess.check_output([binary, "--version"], text=True, timeout=5).strip() == f"scarp {VERSION}", "executable version")
    return binary


def execute(binary, directory, source):
    program = directory / "verify.srp"
    program.write_text(source, encoding="utf-8")
    return subprocess.run([binary, "exec", program], cwd=directory, capture_output=True, text=True, timeout=20)


def qualify(archive, data, curated, systematic):
    with TemporaryDirectory(prefix="scarp-optimal-merge-") as tmp:
        target = Path(tmp)
        binary = verified_binary(archive, target)
        source = data["reference"]
        rows = list(curated.values())
        seen = set(rows)
        generated = []
        if systematic:
            for row in generated_rows():
                if row not in seen:
                    generated.append(row)
                    seen.add(row)
        for row in generated:
            if len(row) <= 7:
                require(optimum(row) == heap_optimum(row), "exhaustive/heap disagreement")
        rows.extend(generated)
        # Keep aggregate interpreter work well inside its default step budget.
        # The input cap still applies independently to every call.
        chunks = []
        pending = []
        for row in rows:
            if len(row) > 16:
                if pending:
                    chunks.append(pending)
                    pending = []
                chunks.append([row])
            else:
                pending.append(row)
                if len(pending) == 20:
                    chunks.append(pending)
                    pending = []
        if pending:
            chunks.append(pending)
        for start, chunk in enumerate(chunks):
            result = execute(binary, target, source + "".join(harness(row, i) for i, row in enumerate(chunk)))
            require(result.returncode == 0 and not result.stderr, f"compiler execution failed at {start}: {result.stderr}")
            require(result.stdout == "".join(map(format_expected, chunk)), f"oracle mismatch in batch {start}: {result.stdout}")
        for name, label, old, new in MUTANTS:
            require(source.count(old) == 1, f"mutant anchor {name}")
            row = curated[label]
            result = execute(binary, target, source.replace(old, new) + harness(row))
            require(result.returncode == 0 and not result.stderr, f"non-executing mutant {name}: {result.stderr}")
            require(result.stdout != format_expected(row), f"surviving mutant {name}")
        print(f"Compiler {VERSION} {COMMIT}; archive SHA-256 {SHA256}")
        print(f"Passed {len(curated)} curated and {len(generated)} systematic compiler cases; {len(MUTANTS)} compiling mutants detected.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--archive", type=Path, help="Use a local copy of the verified Linux archive")
    source.add_argument("--download", action="store_true", help="Retrieve the pinned official Linux archive")
    parser.add_argument("--systematic", action="store_true", help="Replay the generated cases as well")
    args = parser.parse_args(argv)
    if args.systematic and not (args.archive or args.download):
        parser.error("--systematic needs --archive or --download")
    data, curated = audit()
    if args.archive:
        qualify(args.archive.resolve(), data, curated, args.systematic)
    elif args.download:
        with TemporaryDirectory(prefix="scarp-download-") as tmp:
            with urllib.request.urlopen(PIN["archive_url"], timeout=30) as stream:
                payload = stream.read(READ_LIMIT + 1)
            require(len(payload) <= READ_LIMIT, "download size cap")
            path = Path(tmp) / ARCHIVE
            path.write_bytes(payload)
            qualify(path, data, curated, args.systematic)
    else:
        print(f"Audited {len(curated)} curated cases. Compiler was not executed.")


if __name__ == "__main__":
    main()
