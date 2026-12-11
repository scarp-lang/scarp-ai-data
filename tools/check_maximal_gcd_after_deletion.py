"""Independent replay of the leave-one-out GCD candidate on published Scarp."""
import argparse
from functools import reduce
import hashlib
from itertools import product
import math
from pathlib import Path
import random
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from check_individual_batch import read
from check_individual_lookup import MAX, MIN, integer, require
from individual_quality import validate_learning

TASK = "maximal-gcd-after-deletion"
DATA = Path(__file__).resolve().parents[1] / "datasets" / "individual" / "0.0.8-alpha.2" / (TASK + ".json")
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
TARBALL = f"scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz"
PIN = {
    "version": VERSION,
    "commit": COMMIT,
    "archive_url": f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{TARBALL}",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
BINARY_DIGEST = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SIGNATURE = "pure funcra maximal_gcd_after_deletion(values: list<integer>) -> result<tuple<bigint, integer, integer>, string>"
ORACLE = "tools/check_maximal_gcd_after_deletion.py:optimum,divisor_oracle"
SYNTAX = ("tests/bigint_number_theory.rs", "tests/source_list_operations.rs")


def witnesses(values):
    """Fold each literal deletion independently, without prefix/suffix arrays."""
    return [reduce(math.gcd, values[:i] + values[i + 1:], 0) for i in range(len(values))]


def summarize(scores):
    if not scores:
        return (0, -1, 0)
    largest = max(scores)
    return largest, scores.index(largest), scores.count(largest)


def optimum(values):
    if len(values) > 64:
        return "length"
    return summarize(witnesses(values))


def divisor_oracle(values):
    """Small-domain divisibility model independent of Euclidean gcd."""
    if len(values) > 64:
        return "length"
    if any(abs(x) > 255 for x in values):
        raise ValueError("small-domain oracle bound exceeded")
    scores = []
    # A divisor is feasible for a deletion exactly when none of the surviving
    # positions violates that divisor. Zero survivors or only zeros give 0.
    nonzero = sum(x != 0 for x in values)
    for i, value in enumerate(values):
        if nonzero == (value != 0):
            scores.append(0)
            continue
        scores.append(max(
            d for d in range(1, max(map(abs, values)) + 1)
            if sum(x % d != 0 for x in values) == (value % d != 0)
        ))
    return summarize(scores)


def stdout(result):
    if isinstance(result, str):
        return f"error {result}\n"
    return "ok {} {} {}\n".format(*result)


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(values):
    items = ", ".join(map(literal, values))
    subject = f"[list: {items}]" if items else "[list: <integer>]"
    return (
        f"bind original = {subject};\nbind answer = maximal_gcd_after_deletion(original);\n"
        f"assert(original == {subject});\n"
        'match on answer { case Err(e) { print("error", e); }'
        ' case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def audit(path=DATA):
    data = read(path)
    require(data["format"] == "scarp-individual-task/v1" and data["id"] == f"scarp-task-{TASK}", "task identity")
    require(data["signature"] == SIGNATURE and data["reference"].startswith(SIGNATURE + " {\n"), "typed reference")
    require(data["compiler"] == PIN, "immutable published compiler pin")
    require(data["intended_use"] == "curated_training_candidate" and data["license_status"] == "pending_review"
            and data["validation"] == {"status": "pending"}, "pending review gates")
    upstream = f"https://github.com/scarp-lang/scarp/blob/{COMMIT}/"
    require(data["provenance"] == {"kind": "original_generated", "oracle": ORACLE,
                                  "syntax_references": [upstream + name for name in SYNTAX]}, "pinned provenance")
    validate_learning(data)
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= 64, "curated case count")
    labels, seen = {}, set()
    for case in data["cases"]:
        label = case["id"]
        require(type(label) is str and re.fullmatch("[a-z][a-z_0-9]*", label) and label not in labels, "case identity")
        args = case["arguments"]
        require(type(args) is dict and args.keys() == {"values"} and type(args["values"]) is list, "argument layout")
        values = tuple(map(integer, args["values"]))
        require(values not in seen and case["harness"] == harness(values), f"{label}: unique immutable-input harness")
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == {
            "exit_code": 0, "stdout": stdout(optimum(values)), "stderr": "",
        }, f"{label}: deletion oracle agreement")
        labels[label] = values
        seen.add(values)
    return data, labels, seen


def systematic():
    for n in range(7):
        yield from product((-12, -5, 0, 6, 15), repeat=n)
    rng = random.Random(20261211)
    for n in (7, 9, 16, 31, 32, 63, 64, 65, 66):
        for _ in range(13):
            d = rng.choice((2, 6, 21, 63))
            yield tuple(rng.choice((MIN, MAX, 0, d * rng.randrange(-40, 41))) for _ in range(n))
            k = rng.randrange(n)
            yield tuple(1 if i == k else rng.choice((0, d, -d, 3*d)) for i in range(n))
    for n in (63, 64, 65):
        for k in range(n):
            yield (MIN,) * k + (1,) + (MIN,) * (n-k-1)
            yield (0,) * k + (MIN,) + (0,) * (n-k-1)


# Each mutant still verifies and executes normally; a changed outcome must
# identify a wrong-answer regression rather than a parse/runtime failure.
MUTANTS = (
    ("length_boundary", "limit", "if n > 64", "if n >= 64"),
    ("empty_index", "empty", "::Ok((zero, -1, 0))", "::Ok((zero, 0, 0))"),
    ("drop_first_tie", "all_zero", "ties = 1;", "ties = 0;"),
    ("discard_ties", "many_ties", "ties += 1;", "ties += 0;"),
    ("latest_tie", "many_ties", "first == -1 or g > best", "first == -1 or g >= best"),
    ("minimize_gcd", "late_unique", "first == -1 or g > best", "first == -1 or g < best"),
    ("omit_right", "right_survivor", "after_reversed[n - 1 - i]", "zero"),
    ("omit_left", "left_survivor", "bigint_gcd(before[i], after_reversed", "bigint_gcd(zero, after_reversed"),
    ("keep_deleted_left", "late_unique", "bigint_gcd(before[i], after_reversed", "bigint_gcd(before[i + 1], after_reversed"),
    ("keep_deleted_right", "late_unique", "after_reversed[n - 1 - i]", "after_reversed[n - i]"),
    ("wrong_reverse", "asymmetric", "after_reversed[n - 1 - i]", "after_reversed[i]"),
)


def verify_artifacts(binary, archive):
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PIN["archive_sha256"], "published archive digest")
    with tarfile.open(archive, mode="r:gz") as package:
        members = [m for m in package.getmembers() if m.isfile() and m.name.rsplit("/", 1)[-1] == "scarp"]
        require(len(members) == 1, "unique packaged compiler")
        with package.extractfile(members[0]) as member, binary.open("rb") as stream:
            require(hashlib.file_digest(member, "sha256").hexdigest() == BINARY_DIGEST, "archive member digest")
            require(hashlib.file_digest(stream, "sha256").hexdigest() == BINARY_DIGEST, "official executable digest")
    version = subprocess.run([str(binary), "--version"], check=True, capture_output=True, timeout=10)
    require(version.stdout == f"scarp {VERSION}\n".encode() and not version.stderr, "published version")


def replay(binary, archive, data, labels, seen):
    verify_artifacts(binary, archive)
    rows = sorted(set(systematic()) - seen, key=lambda x: (len(x), x))
    cross_checked = 0
    for values in (*seen, *rows):
        if all(abs(x) <= 32 for x in values):
            require(divisor_oracle(values) == optimum(values), "independent divisor agreement")
            cross_checked += 1
    ref = data["reference"] + "\n"
    with TemporaryDirectory(prefix="scarp-maximal-gcd-") as work:
        source = Path(work) / "cases.srp"

        def run(contents, *, batched=False):
            source.write_text(contents, encoding="utf-8", newline="\n")
            verified = subprocess.run([str(binary), "verify", "--", str(source)], cwd=work,
                                      stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            require(verified.returncode == 0 and not verified.stdout and not verified.stderr,
                    f"static compiler failure {verified.returncode}: {verified.stderr!r}")
            quota = ["--max-steps", "10000000"] if batched else []
            executed = subprocess.run([str(binary), "exec", *quota, "--", str(source)], cwd=work,
                                      stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            require(executed.returncode == 0 and not executed.stderr,
                    f"runtime compiler failure {executed.returncode}: {executed.stderr!r}")
            return executed.stdout.decode("utf-8")

        for label, values in labels.items():
            require(run(ref + harness(values)) == stdout(optimum(values)), f"curated mismatch: {label}")
        for offset in range(0, len(rows), 16):
            program, expected = [], []
            for number, values in enumerate(rows[offset:offset + 16], offset):
                name = f"case_{number}"
                program.append(f'{{ print("@{name}");\n{harness(values)}}}\n')
                expected.append(f"@{name}\n{stdout(optimum(values))}")
            require(run(ref + "".join(program), batched=True) == "".join(expected), f"systematic mismatch {offset}")
        for name, label, old, new in MUTANTS:
            require(ref.count(old) == 1, f"ambiguous substitution: {name}")
            values = labels[label]
            require(run(ref.replace(old, new, 1) + harness(values)) != stdout(optimum(values)), f"mutant survived: {name}")
    return len(labels), len(rows), cross_checked, len(MUTANTS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    data, labels, seen = audit()
    curated, systematic_count, cross_checked, mutants = replay(
        args.compiler.resolve(), args.archive.resolve(), data, labels, seen)
    print(f"{curated} curated + {systematic_count} systematic verified and executed; "
          f"{cross_checked} divisor cross-checks; {mutants} compiling wrong-output mutants rejected")


if __name__ == "__main__":
    main()
