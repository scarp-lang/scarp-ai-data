"""Verify the exact maximum-sum increasing subsequence task on published alpha.2."""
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

TASK = "max-sum-increasing-subsequence"
DATA = Path(__file__).resolve().parents[1] / "datasets/individual/0.0.8-alpha.2" / (TASK + ".json")
CAP = 64
PIN = {
    "version": "0.0.8-alpha.2",
    "commit": "65dd873ef80347ca31b29b2e0e7b3d798337a568",
    "archive_url": "https://github.com/scarp-lang/scarp/releases/download/v0.0.8-alpha.2/"
    "scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
BINARY_SHA = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SIGNATURE = (
    "pure funcra max_sum_increasing(values: list<integer>)"
    " -> result<tuple<bigint, bigint, integer>, string>"
)
PROVENANCE = {
    "kind": "original_generated",
    "oracle": "tools/check_max_sum_increasing.py:optimum",
    "syntax_references": [
        f"https://github.com/scarp-lang/scarp/blob/{PIN['commit']}/{path}"
        for path in ("docs/reference/values.md", "examples/persistent_list_updates.srp")
    ],
}


def optimum(values):
    """Reverse DP by first index; each state records its earliest optimal end."""
    if len(values) > CAP:
        return "length"
    if not values:
        return "empty"
    states = {}
    for head in reversed(range(len(values))):
        first = values[head]
        best, ways, ending = first, 1, head
        for tail, (score, count, end) in states.items():
            if first >= values[tail]:
                continue
            candidate = first + score
            if candidate > best:
                best, ways, ending = candidate, count, end
            elif candidate == best:
                ways += count
                ending = min(ending, end)
        states[head] = (best, ways, ending)
    target = max(score for score, _, _ in states.values())
    winning = [(count, end) for score, count, end in states.values() if score == target]
    return target, sum(count for count, _ in winning), min(end for _, end in winning)


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(values):
    body = ", ".join(map(literal, values)) or "<integer>"
    return (f"bind original = [list: {body}];\n"
            "bind answer = max_sum_increasing(original);\n"
            f"assert(original == [list: {body}]);\n"
            'match on answer { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n')


def output(result):
    return f"error {result}\n" if isinstance(result, str) else "ok {} {} {}\n".format(*result)


def audit(path=DATA):
    data = read(path)
    require(data["format"] == "scarp-individual-task/v1" and data["id"] == f"scarp-task-{TASK}", "task identity")
    require(data["compiler"] == PIN and data["provenance"] == PROVENANCE, "exact provenance and pin")
    require(data["intended_use"] == "curated_training_candidate" and data["license_status"] == "pending_review"
            and data["validation"] == {"status": "pending"}, "review gates")
    require(data["signature"] == SIGNATURE and data["reference"].startswith(SIGNATURE + " {\n"), "typed reference")
    validate_learning(data)
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= CAP, "curated case count")
    labels, seen = {}, set()
    for case in data["cases"]:
        label, args = case["id"], case["arguments"]
        require(type(label) is str and re.fullmatch("[a-z][a-z_0-9]*", label) and label not in labels, "unique label")
        require(type(args) is dict and set(args) == {"values"}, "argument fields")
        require(type(args["values"]) is list and len(args["values"]) <= CAP+1, "evidence input cap")
        row = tuple(map(integer, args["values"]))
        require(row not in seen and case["harness"] == harness(row), f"{label}: unique exact harness")
        expected = case["expected"]
        require(type(expected["exit_code"]) is int and expected == {
            "exit_code": 0, "stdout": output(optimum(row)), "stderr": "",
        }, f"{label}: independent oracle agreement")
        labels[label] = row
        seen.add(row)
    return data, labels, seen


def systematic():
    for length in range(8):
        yield from itertools.product((-1, 0, 2), repeat=length)
    rng = random.Random(7892266)
    edges = (MIN, MIN+1, -17, -1, 0, 1, 2, 17, MAX-1, MAX)
    for length in (8, 9, 16, 24, 32, 48, 63, 64, 65):
        yield from sorted({tuple(rng.choice(edges) for _ in range(length)) for _ in range(24)})


MUTANTS = (
    ("non_strict", "strict_duplicate", "values[j] < values[i]", "values[j] <= values[i]"),
    ("lose_zero_tie", "zero_optional", "ways = ways + counts[j];", "ways = ways;"),
    ("incorrect_choice_count", "layered_three", "ways = counts[j];", "ways = one;"),
    ("lose_endpoint_tie", "endpoint_tie", "total = total + ways;", "total = ways;"),
    ("choose_later_end", "endpoint_tie", "total = total + ways;", "total = total + ways; earliest_end = i;"),
    ("clamp_negative", "single_negative", "var local = value;", "var local = bigint_from_integer(0);"),
    ("wrong_count_reset", "layered_three", "total = ways;\n            earliest_end", "total = total + ways;\n            earliest_end"),
    ("reject_exact_cap", "cap_exact", "if size > 64", "if size > 63"),
    ("accept_over_cap", "over_cap", "if size > 64", "if size > 65"),
    ("last_element_only", "optimum_not_last", "return new result<tuple<bigint, bigint, integer>, string>::Ok((best, total, earliest_end));",
     "return new result<tuple<bigint, bigint, integer>, string>::Ok((scores[size - 1], counts[size - 1], size - 1));"),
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
    with TemporaryDirectory(prefix="scarp-max-sum-increasing-") as folder:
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
        for start in range(0, len(rows), 16):
            sources, calls, expected = [], [], []
            for i, row in enumerate(rows[start:start+16], start):
                name = f"case_{i}"
                sources.append(f'funcra {name}() -> unit {{\nprint("@{name}");\n{harness(row)}}}\n')
                calls.append(f"{name}();\n")
                expected.append(f"@{name}\n{output(optimum(row))}")
            require(run(reference + "".join(sources + calls), batch=True) == "".join(expected),
                    f"systematic output at batch {start}")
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
    print(f"{len(audit_result[1])} curated records passed metadata and reverse-ordinal oracle audit")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), args.archive.resolve(strict=True), *audit_result)
