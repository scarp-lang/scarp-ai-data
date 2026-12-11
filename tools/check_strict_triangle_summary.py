"""Verify the strict triangle candidate against pinned released Scarp."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import random
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
TASK = ROOT / "datasets/individual/0.0.8-alpha.2/strict-triangle-summary.json"
MAX_I64 = 2**63 - 1
MIN_I64 = -(2**63)
LIMIT = 32
ARCHIVE_HASH = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
BIN_HASH = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
VERSION = "0.0.8-alpha.2"
URL = ("https://github.com/scarp-lang/scarp/releases/download/v"
       "0.0.8-alpha.2/scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz")


def heron_positive(a, b, c):
    """The sign of 16*area², via arbitrary precision, is decisive."""
    p = a + b + c
    return p * (p - 2 * a) * (p - 2 * b) * (p - 2 * c) > 0


def ordered_count(sides):
    """The sorted two-pointer count runs independently of index witnesses."""
    z = sorted(sides)
    count = 0
    for hi in range(2, len(z)):
        lo, mid = 0, hi - 1
        while lo < mid:
            if z[lo] + z[mid] > z[hi]:
                count += mid - lo
                mid -= 1
            else:
                lo += 1
    return count


def optimum(sides):
    if len(sides) > LIMIT:
        return "length"
    if any(a <= 0 for a in sides):
        return "nonpositive"
    count = ordered_count(sides)
    indices = next((idx for idx in combinations(range(len(sides)), 3)
                    if heron_positive(*(sides[i] for i in idx))), (-1, -1, -1))
    if (count == 0) != (indices[0] == -1):
        raise AssertionError("count and geometric witness disagree")
    return (count, *indices)


def stdout(sides):
    value = optimum(sides)
    if isinstance(value, str):
        return f"error {value}\n"
    return "ok " + " ".join(map(str, value)) + "\n"


def literal(sides):
    rendered = [f"({MIN_I64 + 1} - 1)" if n == MIN_I64 else str(n)
                for n in sides]
    return "[list: " + (", ".join(rendered) or "<integer>") + "]"


def harness(sides):
    values = literal(sides)
    return (f"bind original = {values};\n"
            "bind answer = strict_triangle_summary(original);\n"
            f"assert(original == {values});\n"
            'match on answer { case Err(e) { print("error", e); } '
            'case Ok(v) { print("ok", v[0], v[1], v[2], v[3]); } }\n')


def decode(arguments):
    if type(arguments) is not dict or set(arguments) != {"sides"}:
        raise ValueError("arguments must hold exactly one sides list")
    if type(arguments["sides"]) is not list:
        raise ValueError("sides must be a list")
    result = []
    for value in arguments["sides"]:
        if type(value) is not str or re.fullmatch(r"0|-?[1-9][0-9]*", value) is None:
            raise ValueError("each side must be a canonical signed decimal string")
        if len(value.removeprefix("-")) > 19:
            raise ValueError("side outside signed 64-bit range")
        number = int(value)
        if not MIN_I64 <= number <= MAX_I64:
            raise ValueError("side outside signed 64-bit range")
        result.append(number)
    return result


def load_task(path=TASK):
    record = json.loads(path.read_text(encoding="utf-8"))
    pins = {"version": VERSION, "commit": COMMIT, "archive_url": URL,
            "archive_sha256": ARCHIVE_HASH}
    if record["compiler"] != pins:
        raise ValueError("changed compiler pin")
    if record["license_status"] != "pending_review" or record["validation"] != {"status": "pending"}:
        raise ValueError("this checker does not approve licensing or promotion")
    ids = set()
    inputs = set()
    for item in record["cases"]:
        nums = decode(item["arguments"])
        want = {"exit_code": 0, "stdout": stdout(nums), "stderr": ""}
        if want != item["expected"] or harness(nums) != item["harness"]:
            raise ValueError(f"case mismatch: {item['id']}")
        if item["id"] in ids or tuple(nums) in inputs:
            raise ValueError("repeated case ID or input")
        ids.add(item["id"])
        inputs.add(tuple(nums))
    if not ids:
        raise ValueError("no curated cases")
    return record


def systematic(exclude=()):
    seen = set(exclude)
    small = (1, 2, 3, 4, 7)
    rng = random.Random(12112026)
    choices = (1, 2, 3, 4, 15, 100, 2**62, MAX_I64 - 1, MAX_I64)
    generated = (
        tuple(rng.choices(choices, k=n)) for n in range(7, 34)
        for _ in range(9 if n < 22 else 2)
    )
    specials = [
        [MAX_I64, k, MAX_I64 - k] for k in (1, 2, 31, 4096, 2**30)
    ] + [
        [MAX_I64, k + 1, MAX_I64 - k] for k in (1, 2, 31, 4096, 2**30)
    ] + [
        [2] * n + [invalid] for n in range(33) for invalid in (MIN_I64, -1, 0)
    ]
    exhaustive = (row for n in range(7) for row in product(small, repeat=n))
    for group in (exhaustive, generated, specials):
        for row in group:
            row = tuple(row)
            if row not in seen:
                seen.add(row)
                yield row


def mutants(reference):
    replacements = [
        ("accept_degenerate", "if gap < remaining {", "if gap <= remaining {"),
        ("reject_one_gap_margin", "if gap < remaining {", "if gap + 1 < remaining {"),
        ("zero_side_accepted", "if sides[lane] <= 0 {", "if sides[lane] < 0 {"),
        ("missing_max_length", "if n > 32 {", "if n > 33 {"),
        ("max_length_off_by_one", "if n > 32 {", "if n >= 32 {"),
        ("last_witness", "if count == 0 {", "if count >= 0 {"),
        ("witness_value_not_index", "first_j = j;", "first_j = b;"),
        ("skip_final_index", "repeat n - j - 1 as dk", "repeat n - j - 2 as dk"),
        ("missing_no_triangle_sentinel", "var first_k = -1;", "var first_k = 0;"),
        ("collapse_equal_maxima", "if gap < remaining {", "if gap < remaining and c != larger {"),
        ("wrong_top_side", "if c >= larger {", "if c >= smaller {"),
    ]
    for name, old, new in replacements:
        if reference.count(old) != 1:
            raise ValueError(f"ambiguous or missing mutation anchor {name}")
        yield name, reference.replace(old, new)


def verify_pins(compiler, archive):
    for path, expected in ((compiler, BIN_HASH), (archive, ARCHIVE_HASH)):
        with path.open("rb") as stream:
            actual = sha256(stream.read()).hexdigest()
        if actual != expected:
            raise ValueError(f"release artifact mismatch: {path.name}")
    result = subprocess.run([compiler, "--version"], capture_output=True,
                            check=True, timeout=15)
    if result.stdout.strip() != f"scarp {VERSION}".encode() or result.stderr:
        raise ValueError("unexpected version banner")


def batches(rows, limit=24):
    group = []
    for row in rows:
        if len(row) >= 18:
            if group:
                yield group
                group = []
            yield [row]
        else:
            group.append(row)
            if len(group) == limit:
                yield group
                group = []
    if group:
        yield group


def run(compiler, source, mode):
    cmd = [compiler, mode]
    if mode == "exec":
        cmd += ["--max-steps", "8000000"]
    return subprocess.run([*cmd, source], capture_output=True, timeout=30)


def batch_source(reference, rows):
    return reference + "\n".join("{\n" + harness(row) + "}\n" for row in rows)


def replay(compiler, record, exhaustive=True, mutate=True):
    reference = record["reference"]
    curated = [tuple(decode(case["arguments"])) for case in record["cases"]]
    n_systematic = 0
    detected = 0
    with tempfile.TemporaryDirectory(prefix="scarp-triangles-") as tmp:
        program = Path(tmp) / "case.srp"

        def exercise(rows):
            program.write_text(batch_source(reference, rows), encoding="utf-8")
            ok = run(compiler, program, "verify")
            if (ok.returncode, ok.stdout, ok.stderr) != (0, b"", b""):
                raise AssertionError(("static verification", rows, ok.stderr))
            actual = run(compiler, program, "exec")
            expect = "".join(stdout(row) for row in rows).encode()
            if (actual.returncode, actual.stdout, actual.stderr) != (0, expect, b""):
                raise AssertionError(("execution", rows, actual.stdout, actual.stderr, expect))

        for group in batches(curated):
            exercise(group)
        # Exercise all 4,960 combinations in one call using the compiler's
        # own default work quota, not the explicit quota used by batching.
        worst = (MAX_I64,) * LIMIT
        program.write_text(batch_source(reference, [worst]), encoding="utf-8")
        default = subprocess.run([compiler, "exec", program], capture_output=True, timeout=30)
        if (default.returncode, default.stdout, default.stderr) != (0, stdout(worst).encode(), b""):
            raise AssertionError(("maximal default quota", default.stdout, default.stderr))
        if exhaustive:
            for group in batches(systematic(curated)):
                exercise(group)
                n_systematic += len(group)
        if mutate:
            mutation_inputs = [
                (1, 2, 3), (2, 2, 3), (0, 1, 1), (2,) * 33, (2,) * 32,
                (2, 2, 2, 2), (2, 3, 4), (1, 4, 3), (1, 1, 1),
                (MAX_I64, 3, MAX_I64 - 1), (1, 6, 2),
            ]
            for label, replacement in mutants(reference):
                program.write_text(batch_source(replacement, mutation_inputs), encoding="utf-8")
                checked = run(compiler, program, "verify")
                if (checked.returncode, checked.stdout, checked.stderr) != (0, b"", b""):
                    raise AssertionError((label, "mutation failed to compile", checked.stderr))
                out = run(compiler, program, "exec")
                expect = "".join(stdout(row) for row in mutation_inputs).encode()
                if out.returncode != 0 or out.stderr:
                    raise AssertionError((label, "mutation must finish with a wrong answer", out.stderr))
                if out.stdout == expect:
                    raise AssertionError((label, "mutation survived"))
                detected += 1
    return len(curated), n_systematic, detected


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--task", default=TASK, type=Path)
    parser.add_argument("--curated-only", action="store_true")
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    verify_pins(compiler, args.archive)
    results = replay(compiler, load_task(args.task),
                     exhaustive=not args.curated_only, mutate=not args.curated_only)
    print(f"{results[0]} curated, {results[1]} systematic, "
          f"{results[2]} compiling wrong-output mutants rejected")
    print("Official default work quota: one maximum 32-side call returned 4960 triples.")


if __name__ == "__main__":
    main()
