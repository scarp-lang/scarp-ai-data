"""Check the candidate envelope and replay the exact shipped Scarp compiler."""
import argparse
from functools import lru_cache
import hashlib
from itertools import product
from pathlib import Path
import random
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from check_individual_batch import read
from check_individual_lookup import require
from individual_quality import I64_MAX, I64_MIN, scalar, validate_learning

TASK = "shortest-missing-binary-subsequence"
DATA = Path(__file__).resolve().parents[1] / "datasets" / "individual" / "0.0.8-alpha.2" / f"{TASK}.json"
SIGNATURE = "pure funcra shortest_missing_binary_subsequence(xs: list<integer>) -> result<string, string>"
PIN = {
    "version": "0.0.8-alpha.2",
    "commit": "65dd873ef80347ca31b29b2e0e7b3d798337a568",
    "archive_url": "https://github.com/scarp-lang/scarp/releases/download/v0.0.8-alpha.2/"
                   "scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
EXECUTABLE_SHA256 = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SYNTAX_PATHS = ("examples/loops.srp", "tests/source_list_operations.rs")
PROVENANCE = {
    "kind": "original_generated",
    "oracle": "tools/check_shortest_missing_binary_subsequence.py:expected",
    "syntax_references": [f'https://github.com/scarp-lang/scarp/blob/{PIN["commit"]}/{name}' for name in SYNTAX_PATHS],
}


def word_count(row, width):
    """Count distinct words of exact length by scanning their final positions."""
    if width > len(row):
        return 0
    counts = [1] + [0] * width
    prior_tails = [[0] * (width + 1) for _ in range(2)]
    for bit in row:
        previous = prior_tails[bit]
        for length in range(width, 0, -1):
            # Earlier endings with this symbol are all regenerated now.
            appended = counts[length - 1]
            counts[length] += appended - previous[length]
            previous[length] = appended
    return counts[width]


def expected(row):
    """Find the first unoccupied fixed-width prefix by exact language counts."""
    if len(row) > 64:
        return "error length\n"
    if any(bit not in (0, 1) for bit in row):
        return "error alphabet\n"

    @lru_cache(maxsize=None)
    def count(start, width):
        return word_count(row[start:], width)

    width = next(k for k in range(1, len(row) // 2 + 2) if count(0, k) < (1 << k))
    prefix, start = [], 0
    for remaining in range(width - 1, -1, -1):
        for bit in (0, 1):
            first = row.index(bit, start) if bit in row[start:] else -1
            present = count(first + 1, remaining) if first >= 0 else 0
            if present < (1 << remaining):
                prefix.append(str(bit))
                if first < 0:
                    return "ok " + "".join(prefix) + "0" * remaining + "\n"
                start = first + 1
                break
        else:
            raise AssertionError("at least one child of a deficient prefix must be deficient")
    return "ok " + "".join(prefix) + "\n"


def harness(row):
    values = ["(-9223372036854775807 - 1)" if x == I64_MIN else scalar(x, "integer") for x in row]
    collection = "[list: " + (", ".join(values) if values else "<integer>") + "]"
    return (
        f"bind original = {collection};\n"
        "bind answer = shortest_missing_binary_subsequence(original);\n"
        f"assert(original == {collection});\n"
        'match on answer { case Err(reason) { print("error", reason); }'
        ' case Ok(word) { print("ok", word); } }\n'
    )


def audit(path=DATA):
    data = read(path)
    require(data.get("format") == "scarp-individual-task/v1", "record format")
    require(data.get("id") == f"scarp-task-{TASK}", "candidate identity")
    source = data.get("reference")
    require(data.get("signature") == SIGNATURE and type(source) is str
            and source.startswith(SIGNATURE + " {\n"), "typed reference")
    require(type(data.get("contract")) is str and bool(data["contract"].strip()), "contract")
    require(data.get("compiler") == PIN and data.get("provenance") == PROVENANCE, "pinned provenance")
    require(data.get("intended_use") == "curated_training_candidate" and data.get("license_status") == "pending_review"
            and data.get("validation") == {"status": "pending"}, "candidate review gates")
    validate_learning(data)
    cases = data.get("cases")
    require(type(cases) is list and 0 < len(cases) <= 64, "curated record cap")
    labels, seen = {}, set()
    for case in cases:
        require(type(case) is dict and case.keys() == {"id", "arguments", "harness", "expected"}, "case fields")
        label, args = case["id"], case["arguments"]
        require(type(label) is str and re.fullmatch(r"[a-z][a-z_0-9]*", label) and label not in labels, "case label")
        require(type(args) is dict and args.keys() == {"xs"}, f"{label}: argument fields")
        require(type(args["xs"]) is list and len(args["xs"]) <= 80, f"{label}: bounded input material")
        require(all(type(x) is int and I64_MIN <= x <= I64_MAX for x in args["xs"]), f"{label}: signed integers")
        row = tuple(args["xs"])
        require(row not in seen and case["harness"] == harness(row), f"{label}: unique deterministic input")
        result = case["expected"]
        require(type(result) is dict and type(result.get("exit_code")) is int and result == {
            "exit_code": 0, "stdout": expected(row), "stderr": "",
        }, f"{label}: exact oracle")
        labels[label] = row
        seen.add(row)
    return source, labels, seen


def sample_domain():
    for n in range(12):
        yield from product((0, 1), repeat=n)
    for n in range(1, 17):
        for position in range(n):
            for invalid in (-1, 2):
                for fill in (0, 1) if n > 1 else (0,):
                    yield (fill,) * position + (invalid,) + (fill,) * (n - position - 1)
    rng = random.Random(1837)
    for n in (12, 17, 31, 32, 47, 62, 63, 64, 65, 66, 80):
        for _ in range(48):
            yield tuple(rng.randrange(2) for _ in range(n))
    for n in (12, 15, 32, 63, 64):
        for split in range(n + 1):
            yield (0,) * split + (1,) * (n - split)
            yield (1,) * split + (0,) * (n - split)
    for n in (32, 63, 64, 65, 80):
        for index in (0, n // 2, n - 1):
            for invalid in (I64_MIN, I64_MAX):
                row = [i % 2 for i in range(n)]
                row[index] = invalid
                yield tuple(row)


MUTANTS = (
    ("prefer_one_when_tied", "both_first_bits_tie", "cost_zero <= cost_one", "cost_zero < cost_one"),
    ("choose_the_longer_word", "all_zero", "cost_zero <= cost_one", "cost_zero >= cost_one"),
    ("ignore_last_invalid_symbol", "invalid_end", "while i < n {", "while i + 1 < n {"),
    ("reject_length_64", "limit_alternating", "if n > 64", "if n >= 64"),
    ("permit_length_65", "oversize_binary", "if n > 64", "if n > 65"),
    ("latest_not_earliest_embedding", "only_late_zero", "if xs[i] == 0 { zero = i; } else { one = i; }",
     "if xs[i] == 0 { if zero == n { zero = i; } } else { if one == n { one = i; } }"),
    ("reverse_witness", "ones_then_zeros", 'else { answer = answer + "1"; }',
     'else { answer = "1" + answer; }'),
    ("reject_one", "all_one", "xs[i] != 0 and xs[i] != 1", "xs[i] != 0"),
)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_artifacts(binary, archive):
    require(digest(archive) == PIN["archive_sha256"], "release archive digest")
    with tarfile.open(archive, "r:gz") as package:
        members = [m for m in package.getmembers() if m.isfile() and m.name.rsplit("/", 1)[-1] == "scarp"]
        require(len(members) == 1, "single official executable member")
        with package.extractfile(members[0]) as member:
            require(hashlib.file_digest(member, "sha256").hexdigest() == EXECUTABLE_SHA256, "archive executable digest")
    require(digest(binary) == EXECUTABLE_SHA256, "supplied executable digest")
    version = subprocess.run([str(binary), "--version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    require((version.returncode, version.stdout, version.stderr) == (0, b"scarp 0.0.8-alpha.2\n", b""), "CLI version")


def replay(binary, archive, reference, labels, seen):
    verify_artifacts(binary, archive)
    rows = [row for row in dict.fromkeys(sample_domain()) if row not in seen]
    with TemporaryDirectory(prefix="scarp-missing-binary-subsequence-") as work:
        source = Path(work) / "candidate.srp"

        def run(contents, *, batched=False):
            source.write_text(contents, encoding="utf-8", newline="\n")
            limits = ["--max-steps", "4000000"] if batched else []
            completed = subprocess.run([str(binary), "exec", *limits, "--", str(source)], cwd=work,
                                       stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            require(completed.returncode == 0 and not completed.stderr,
                    f"CLI failure: {completed.returncode} {completed.stderr!r}")
            return completed.stdout.decode("utf-8")

        for label, row in labels.items():
            require(run(reference + harness(row)) == expected(row), f"{label}: curated mismatch")
        for start in range(0, len(rows), 20):
            defs, calls, oracle = [], [], []
            for index, row in enumerate(rows[start:start + 20], start):
                name = f"case_{index}"
                defs.append(f'funcra {name}() -> unit {{\nprint("@{name}");\n{harness(row)}}}\n')
                calls.append(f"{name}();\n")
                oracle.append(f"@{name}\n{expected(row)}")
            require(run(reference + "\n" + "".join(defs + calls), batched=True) == "".join(oracle),
                    f"systematic batch {start}: exact CLI mismatch")
        for name, label, old, new in MUTANTS:
            require(reference.count(old) == 1 and old != new, f"{name}: mutation anchor")
            row = labels[label]
            correct = expected(row)
            mutated = run(reference.replace(old, new, 1) + harness(row))
            require(mutated != correct, f"{name}: mutant survived")
            print(f"{name} ({label}): {correct.strip()} != {mutated.strip()}")
    print(f"{len(labels)} curated + {len(rows)} unique systematic executions; {len(MUTANTS)} compiling mutants killed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if bool(args.compiler) != bool(args.archive):
        parser.error("supply both the official executable and archive to replay")
    checked = audit()
    print(f"{len(checked[1])} curated envelopes and exact expected outputs verified")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), args.archive.resolve(strict=True), *checked)


if __name__ == "__main__":
    main()
