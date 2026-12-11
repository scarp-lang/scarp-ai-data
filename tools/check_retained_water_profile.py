"""Verify the bounded exact retained-water candidate against Scarp alpha.2."""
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

TASK = "retained-water-profile"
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
    "pure funcra retained_water_profile(heights: list<integer>)"
    " -> result<tuple<bigint, integer, integer>, string>"
)
SYNTAX = ("docs/reference/values.md", "examples/loops.srp")


def depths_by_level(row):
    """Integrate enclosed runs over horizontal levels, not pointer maxima."""
    depths = [0] * len(row)
    floor = 0
    for ceiling in sorted(set(height for height in row if height > 0)):
        # Between floor and ceiling the cells at or above the ceiling
        # do not change. Only gaps between their outer ends hold water.
        walls = [i for i, height in enumerate(row) if height >= ceiling]
        for j in range(walls[0] + 1, walls[-1]):
            if row[j] < ceiling:
                depths[j] += ceiling - floor
        floor = ceiling
    return depths


def optimum(row):
    if len(row) > 64:
        return "length"
    if any(height < 0 for height in row):
        return "negative"
    depths = depths_by_level(row)
    peak = max(depths, default=0)
    return sum(depths), depths.index(peak) if peak else -1, sum(d > 0 for d in depths)


def stdout(value):
    if isinstance(value, str):
        return f"error {value}\n"
    total, earliest, wet = value
    return f"ok {total} {earliest} {wet}\n"


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(row):
    items = ", ".join(map(literal, row))
    collection = f"[list: {items}]" if items else "[list: <integer>]"
    return (
        f"bind original = {collection};\n"
        "bind answer = retained_water_profile(original);\n"
        f"assert(original == {collection});\n"
        'match on answer { case Err(e) { print("error", e); }'
        ' case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def provenance():
    base = f'https://github.com/scarp-lang/scarp/blob/{PIN["commit"]}/'
    return {
        "kind": "original_generated",
        "oracle": "tools/check_retained_water_profile.py:optimum",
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
            type(args) is dict and args.keys() == {"heights"}
            and type(args["heights"]) is list and len(args["heights"]) <= 65,
            "argument layout",
        )
        row = tuple(map(integer, args["heights"]))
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
    """Exhaust short profiles; target enormous depths and capped lengths."""
    rows = {row for n in range(9) for row in product((0, 1, 3), repeat=n)}
    rows.update(row for n in range(5) for row in product((MIN, -1, 0, 2, MAX - 1, MAX), repeat=n))
    rng = random.Random(2967)
    for n in (9, 16, 32, 63, 64, 65):
        for trial in range(36):
            row = [rng.choice((0, 1, MAX - 1, MAX, rng.randrange(MAX + 1))) for _ in range(n)]
            if trial % 3 == 0:
                row[0] = row[-1] = MAX
            if trial % 7 == 1:
                row[0 if trial % 2 else -1] = MIN
            rows.update((tuple(row), tuple(reversed(row))))
    return sorted(rows, key=lambda row: (len(row), row))


MUTANTS = (
    ("reject_length_64", "cap_64", "if n > 64", "if n >= 64"),
    ("accept_length_65", "cap_65", "if n > 64", "if n > 65"),
    ("accept_negative", "negative_single", "heights[j] < 0", "heights[j] < -1"),
    ("wrong_dry_sentinel", "empty", "var earliest = -1;", "var earliest = 0;"),
    ("prefer_later_tie", "split_equal_depth", "pos < earliest", "pos > earliest"),
    ("lose_wet_count", "one_basin", "wet += 1;", "wet += 0;"),
    ("truncate_total", "big_volume", "total += bigint_from_integer(depth);",
     "total = (total + bigint_from_integer(depth)) % bigint_from_integer(9223372036854775807);"),
    ("skip_right_depth", "right_wall_smaller", "depth = right_peak - next;", "depth = 0;"),
    ("compare_wider_peak", "right_wall_smaller", "left_peak <= right_peak", "left_peak >= right_peak"),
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
    with TemporaryDirectory(prefix="scarp-retained-water-") as work:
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
