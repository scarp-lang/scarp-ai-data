"""Verify the exact adjacent-swap token alignment task on published alpha.2."""
import argparse
import hashlib
import itertools
import random
import re
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from check_individual_batch import read
from check_individual_lookup import MAX, MIN, integer, require
from individual_quality import validate_learning

TASK = "edit-alignment-adjacent-swap"
DATA = Path(__file__).resolve().parents[1] / "datasets/individual/0.0.8-alpha.2" / (TASK + ".json")
CAP = 32
PIN = {
    "version": "0.0.8-alpha.2",
    "commit": "65dd873ef80347ca31b29b2e0e7b3d798337a568",
    "archive_url": "https://github.com/scarp-lang/scarp/releases/download/v0.0.8-alpha.2/"
    "scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
BINARY_SHA = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SIGNATURE = (
    "pure funcra edit_alignment(left: list<integer>, right: list<integer>)"
    " -> result<tuple<integer, bigint>, string>"
)
PROVENANCE = {
    "kind": "original_generated",
    "oracle": "tools/check_edit_alignment.py:optimum",
    "syntax_references": [
        f"https://github.com/scarp-lang/scarp/blob/{PIN['commit']}/{path}"
        for path in ("docs/reference/values.md", "examples/persistent_list_updates.srp")
    ],
}


def edges(left, right, i, j):
    """Outgoing edges of the monotone prefix-alignment graph."""
    n, m = len(left), len(right)
    if i < n:
        yield i + 1, j, 1
    if j < m:
        yield i, j + 1, 1
    if i < n and j < m:
        yield i + 1, j + 1, int(left[i] != right[j])
    if (i + 1 < n and j + 1 < m and left[i] != left[i+1] and
            (left[i+1], left[i]) == right[j:j+2]):
        yield i + 2, j + 2, 1


def optimum(pair):
    """Push shortest-path costs/counts forward in anti-diagonal order."""
    left, right = pair
    n, m = len(left), len(right)
    if max(n, m) > CAP:
        return "length"
    reached = {(0, 0): (0, 1)}
    for level in range(n + m + 1):
        for i in range(max(0, level-m), min(level, n)+1):
            j = level-i
            best, ways = reached[i, j]
            for a, b, weight in edges(left, right, i, j):
                old = reached.get((a, b))
                score = best + weight
                if old is None or score < old[0]:
                    reached[a, b] = score, ways
                elif score == old[0]:
                    reached[a, b] = score, old[1] + ways
    return reached[n, m]


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(pair):
    a, b = (", ".join(map(literal, row)) or "<integer>" for row in pair)
    return (f"bind left_input = [list: {a}];\n"
            f"bind right_input = [list: {b}];\n"
            "bind answer = edit_alignment(left_input, right_input);\n"
            f"assert(left_input == [list: {a}]);\n"
            f"assert(right_input == [list: {b}]);\n"
            'match on answer { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v[0], v[1]); } }\n')


def output(result):
    return f"error {result}\n" if isinstance(result, str) else "ok {} {}\n".format(*result)


def audit(path=DATA):
    data = read(path)
    require(data["format"] == "scarp-individual-task/v1" and data["id"] == f"scarp-task-{TASK}", "task identity")
    require(data["compiler"] == PIN and data["provenance"] == PROVENANCE, "exact provenance and pin")
    require(data["intended_use"] == "curated_training_candidate" and data["license_status"] == "pending_review"
            and data["validation"] == {"status": "pending"}, "review gates")
    require(data["signature"] == SIGNATURE and SIGNATURE + " {\n" in data["reference"], "typed reference")
    validate_learning(data)
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= 64, "curated case count")
    labels, seen = {}, set()
    for case in data["cases"]:
        label, args = case["id"], case["arguments"]
        require(type(label) is str and re.fullmatch("[a-z][a-z_0-9]*", label) and label not in labels, "unique label")
        require(type(args) is dict and set(args) == {"left", "right"}, "argument fields")
        require(all(type(row) is list and len(row) <= CAP+1 for row in args.values()), "evidence input cap")
        pair = tuple(tuple(map(integer, args[key])) for key in ("left", "right"))
        require(pair not in seen and case["harness"] == harness(pair), f"{label}: unique exact harness")
        expected = case["expected"]
        require(type(expected["exit_code"]) is int and expected == {
            "exit_code": 0, "stdout": output(optimum(pair)), "stderr": "",
        }, f"{label}: graph oracle agreement")
        labels[label] = pair
        seen.add(pair)
    return data, labels, seen


def systematic():
    for alphabet, limit in (((-1, 2), 5), ((0, 1, 2), 3)):
        words = [v for size in range(limit+1) for v in itertools.product(alphabet, repeat=size)]
        yield from itertools.product(words, repeat=2)
    rng = random.Random(820021)
    alphabet = (MIN, MIN+1, -1, 0, 1, MAX-1, MAX)
    for n, m in ((6, 7), (9, 4), (12, 12), (17, 24), (31, 32), (32, 32), (33, 32), (32, 33)):
        for _ in range(12):
            yield tuple(rng.choices(alphabet, k=n)), tuple(rng.choices(alphabet, k=m))


MUTANTS = (
    ("count_first_only", "repeat_drop", "first[1] + second[1]", "first[1]"),
    ("unit_match", "identity", "change = 0;", "change = 1;"),
    ("free_substitution", "replace", "var change = 1;", "var change = 0;"),
    ("no_swap", "single_swap", "if a != b and", "if a == b and"),
    ("double_swap_cost", "single_swap", "swap[0] + 1", "swap[0] + 2"),
    ("wrong_swap_count", "swap_tie", "swap[1]", "one"),
    ("wrong_insert_row", "insert_only", "list_push(previous, (j, one))", "list_push(previous, (0, one))"),
    ("wrong_delete_column", "delete_only", "[list: (i, one)]", "[list: (0, one)]"),
    ("wrong_insert_step", "insert_middle", "beside[0] + 1", "beside[0] + 2"),
    ("reject_exact_cap", "cap_identity", "if rows > 32 or", "if rows > 31 or"),
    ("accept_excess_right", "right_too_long", "or cols > 32", "or cols > 33"),
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_artifacts(binary, archive):
    require(digest(archive) == PIN["archive_sha256"] and digest(binary) == BINARY_SHA, "published artifact hashes")
    with tarfile.open(archive, "r:gz") as package:
        members = [m for m in package.getmembers() if m.isfile() and m.name.rsplit("/", 1)[-1] == "scarp"]
        require(len(members) == 1, "unique compiler member")
        with package.extractfile(members[0]) as member:
            require(hashlib.file_digest(member, "sha256").hexdigest() == BINARY_SHA, "exact compiler archive member")
    version = subprocess.run([str(binary), "--version"], check=True, capture_output=True, timeout=10)
    require(version.stdout == b"scarp 0.0.8-alpha.2\n" and not version.stderr, "published compiler version")


def replay(binary, archive, data, labels, seen):
    verify_artifacts(binary, archive)
    rows = list(dict.fromkeys(row for row in systematic() if row not in seen))
    reference = data["reference"].rstrip() + "\n"
    with TemporaryDirectory(prefix="scarp-edit-alignment-") as folder:
        path = Path(folder) / "task.srp"

        def run(source, *, batch=False):
            raw = source.encode()
            path.write_bytes(raw)
            commands = (("verify", "--", str(path)),
                        ("exec", *(("--max-steps", "4000000") if batch else ()), "--", str(path)))
            for command in commands:
                p = subprocess.run([str(binary), *command], cwd=folder, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=25)
                require(p.returncode == 0 and not p.stderr,
                        f"{command[0]} failed ({p.returncode}): {p.stderr.decode(errors='replace')}")
                require(path.read_bytes() == raw, "source byte change")
                if command[0] == "verify":
                    require(not p.stdout, "unexpected verifier output")
            return p.stdout.decode()

        for label, row in labels.items():
            require(run(reference + harness(row)) == output(optimum(row)), f"curated output: {label}")
        start = 0
        while start < len(rows):
            size = 8 if all(max(map(len, row)) <= 8 for row in rows[start:start+8]) else 1
            sources, calls, expected = [], [], []
            for i, row in enumerate(rows[start:start+size], start):
                name = f"case_{i}"
                sources.append(f'funcra {name}() -> unit {{\nprint("@{name}");\n{harness(row)}}}\n')
                calls.append(f"{name}();\n")
                expected.append(f"@{name}\n{output(optimum(row))}")
            require(run(reference + "".join(sources + calls), batch=True) == "".join(expected),
                    f"systematic output at batch {start}")
            start += size
        for name, case, before, after in MUTANTS:
            require(reference.count(before) == 1, f"ambiguous mutant: {name}")
            row = labels[case]
            require(run(reference.replace(before, after, 1) + harness(row)) != output(optimum(row)),
                    f"compiling wrong-output mutant survived: {name}")
    print(f"{len(labels)} curated, {len(rows)} systematic verify/exec cases, {len(MUTANTS)} compiling wrong-output mutants")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler", type=Path)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    if bool(args.compiler) != bool(args.archive):
        cli.error("--compiler and --archive must be supplied together")
    audit_result = audit()
    print(f"{len(audit_result[1])} curated records passed metadata and forward acyclic graph oracle audit")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), args.archive.resolve(strict=True), *audit_result)
