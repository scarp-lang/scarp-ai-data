"""Qualify the exact reverse-pair candidate with a checksum-pinned Scarp CLI."""
import argparse
from bisect import bisect_left, bisect_right
import hashlib
import itertools
import json
from pathlib import Path
import random
import re
import subprocess
import tarfile
import tempfile

SLUG = "reverse-pair-summary"
ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "datasets" / "individual" / "0.0.8-alpha.2" / f"{SLUG}.json"
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
ARCHIVE = f"scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz"
ARCHIVE_URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}"
ARCHIVE_SHA256 = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
MIN = -(1 << 63)
MAX = (1 << 63) - 1
HALF = 1 << 62
CAP = 64

CURATED = {
    "empty": (),
    "single_negative": (-5,),
    "single_minimum": (MIN,),
    "equal_zero": (0, 0),
    "equal_positive": (4, 4),
    "equal_negative": (-4, -4),
    "strict_equal_double": (6, 3),
    "one_above_double": (7, 3),
    "one_below_double": (5, 3),
    "negative_equal_double": (-6, -3),
    "negative_one_above_double": (-5, -3),
    "lex_first_left": (3, 6, 2, 1),
    "lex_first_right": (9, 4, 3, 2),
    "late_left": (1, 8, 3),
    "count_distinguishes_inversion": (8, 7, 6, 5),
    "right_above_positive_boundary": (MAX, HALF),
    "right_just_inside_positive_boundary": (MAX, HALF - 1),
    "right_positive_boundary_equality": (MAX - 1, HALF - 1),
    "right_below_negative_boundary": (MIN, -HALF - 1),
    "right_at_negative_boundary_equality": (MIN, -HALF),
    "right_at_negative_boundary_strict": (MIN + 1, -HALF),
    "right_inside_negative_boundary": (MIN + 3, -HALF + 1),
    "all_extremes": (MAX, MIN, HALF, -HALF, 0, MIN, MAX),
    "mixed_order": (7, -5, 0, 11, 4, -9, 10, 5),
    "max_all_pairs": (MIN,) * CAP,
    "max_no_pairs": (MAX,) * CAP,
    "max_alternating_extremes": (MAX, MIN) * (CAP // 2),
    "oversize": (1,) * (CAP + 1),
    "oversize_before_products": (MAX, MIN) * (CAP // 2 + 1),
}


def decode_value(value):
    """Read exact signed decimal text; JavaScript numbers cannot hold all i64s."""
    if type(value) is not str or not re.fullmatch(r"0|-?[1-9][0-9]{0,18}", value):
        raise ValueError(f"not a canonical signed decimal string: {value!r}")
    n = int(value)
    if not MIN <= n <= MAX:
        raise ValueError(f"not a signed 64-bit integer: {value!r}")
    return n


def expected(xs):
    """Fenwick prefix counts over earlier x; suffix minimum selects first i."""
    if len(xs) > CAP:
        return "error length"
    if not xs:
        return "ok 0 -1 -1"
    points = sorted(set(xs))
    observed = [0] * (len(points) + 1)
    total = 0
    for j, y in enumerate(xs):
        q = bisect_right(points, 2 * y)
        earlier_at_most_double = 0
        while q:
            earlier_at_most_double += observed[q]
            q -= q & -q
        total += j - earlier_at_most_double
        q = bisect_left(points, y) + 1
        while q < len(observed):
            observed[q] += 1
            q += q & -q
    # A row exists exactly when x exceeds twice its smallest right operand.
    if not total:
        return "ok 0 -1 -1"
    row = -1
    suffix_min = xs[-1]
    for i in range(len(xs) - 2, -1, -1):
        if xs[i] > 2 * suffix_min:
            row = i
        suffix_min = min(suffix_min, xs[i])
    assert row != -1
    column = next(j for j in range(row + 1, len(xs)) if xs[row] > 2 * xs[j])
    return f"ok {total} {row} {column}"


def list_literal(xs):
    return "[list: " + (", ".join(map(str, xs)) if xs else "<integer>") + "]"


def harness(xs):
    literal = list_literal(xs)
    return (
        f"bind xs = {literal};\n"
        "bind answer = reverse_pair_summary(xs);\n"
        'match on answer { case Err(reason) { print("error", reason); } '
        'case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
        f"assert(xs == {literal});\n"
    )


def exact_rows(record):
    rows = []
    if record["format"] != "scarp-individual-task/v1" or record["id"] != f"scarp-task-{SLUG}":
        raise ValueError("wrong task format or identity")
    if record["compiler"] != {"version": VERSION, "commit": COMMIT,
                              "archive_url": ARCHIVE_URL, "archive_sha256": ARCHIVE_SHA256}:
        raise ValueError("compiler binding differs")
    if record["license_status"] != "pending_review" or record["validation"] != {"status": "pending"}:
        raise ValueError("candidate must remain pending")
    if [row["id"] for row in record["cases"]] != list(CURATED):
        raise ValueError("curated identities or order differ")
    for row in record["cases"]:
        if set(row["arguments"]) != {"xs"} or type(row["arguments"]["xs"]) is not list:
            raise ValueError(f"wrong argument shape: {row['id']}")
        xs = tuple(map(decode_value, row["arguments"]["xs"]))
        want = {"exit_code": 0, "stdout": expected(xs) + "\n", "stderr": ""}
        if xs != CURATED[row["id"]] or row["harness"] != harness(xs) or row["expected"] != want:
            raise ValueError(f"curated evidence drift: {row['id']}")
        rows.append(xs)
    if len(rows) != len(set(rows)):
        raise ValueError("duplicate curated inputs")
    return rows


def systematic():
    cases = {case for n in range(6) for case in itertools.product((-3, -1, 0, 1, 3), repeat=n)}
    edges = (MIN, MIN + 1, -HALF - 1, -HALF, -HALF + 1, -1, 0, 1,
             HALF - 1, HALF, HALF + 1, MAX - 1, MAX)
    cases.update(itertools.product(edges, repeat=2))
    for y in (*edges, -17, 17):
        for delta in (-2, -1, 0, 1, 2):
            x = 2 * y + delta
            if MIN <= x <= MAX:
                cases.add((x, y))
                cases.add((y, x))
                cases.add((MAX, x, MIN, y))
    rng = random.Random(20261211043008)
    for n in (3, 4, 6, 8, 16, 31, 32, 33, 63, 64, 65, 66, 80):
        for mode in range(4):
            for _ in range(8):
                if mode == 0:
                    xs = tuple(rng.choice(edges) for _ in range(n))
                elif mode == 1:
                    xs = tuple(rng.randrange(MIN, MAX + 1) for _ in range(n))
                elif mode == 2:
                    xs = tuple(rng.randrange(-11, 12) for _ in range(n))
                else:
                    xs = tuple(sorted(rng.choice(edges) for _ in range(n)))
                cases.add(xs)
                cases.add(xs[::-1])
    return sorted(cases - set(CURATED.values()), key=lambda x: (len(x), x))


def batches(rows):
    batch = []
    work = 0
    for xs in rows:
        n = len(xs)
        proxy = 1 + min(n, CAP) * (min(n, CAP) - 1) // 2
        if batch and (work + proxy > 6500 or len(batch) == 32):
            yield batch
            batch, work = [], 0
        batch.append(xs)
        work += proxy
    if batch:
        yield batch


def authenticate(compiler, archive):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("official archive checksum mismatch")
    prefix = f"scarp-{VERSION}-x86_64-unknown-linux-gnu/"
    with tarfile.open(archive, "r:gz") as package:
        members = {member.name.removeprefix("./"): member for member in package.getmembers() if member.isfile()}
        raw_binary = package.extractfile(members[prefix + "scarp"]).read()
        info = package.extractfile(members[prefix + "BUILD-INFO.txt"]).read().decode()
    if hashlib.sha256(raw_binary).digest() != hashlib.sha256(compiler.read_bytes()).digest():
        raise ValueError("binary does not match checksum-verified package")
    required = {f"version={VERSION}", f"commit={COMMIT}", "target=x86_64-unknown-linux-gnu"}
    if not required <= set(info.splitlines()):
        raise ValueError("package build-info identity differs")
    version = subprocess.run([compiler, "--version"], capture_output=True, text=True, check=True, timeout=10)
    if version.stdout != f"scarp {VERSION}\n" or version.stderr:
        raise ValueError("unexpected version output")
    return hashlib.sha256(raw_binary).hexdigest()


def statements(rows):
    return "\n".join("{\n" + harness(xs) + "}" for xs in rows)


def invoke(compiler, reference, rows):
    with tempfile.TemporaryDirectory(prefix="scarp-reverse-pair-") as temp:
        src = Path(temp) / "case.srp"
        src.write_text(reference + "\n" + statements(rows) + "\n", encoding="utf-8")
        checked = subprocess.run([compiler, "verify", src], capture_output=True, timeout=30)
        if checked.returncode or checked.stdout or checked.stderr:
            raise RuntimeError(f"compiler did not verify {len(rows)} cases: {checked.stderr}")
        run = subprocess.run([compiler, "exec", src], capture_output=True, timeout=30)
        if run.returncode or run.stderr:
            raise RuntimeError(f"compiler did not execute {len(rows)} cases: {run.stderr}")
        return decode_stdout(run.stdout, len(rows))


def decode_stdout(raw, count):
    lines = raw.split(b"\n")
    if len(lines) != count + 1 or lines[-1] or any(not line or b"\r" in line for line in lines[:-1]):
        raise RuntimeError(f"unexpected line count/termination: {raw!r}")
    return [line.decode("ascii") for line in lines[:-1]]


MUTANTS = {
    "inclusive_threshold": ("x > 2 * y", "x >= 2 * y", "strict_equal_double"),
    "wrong_negative_branch": ("{ return true; }", "{ return false; }", "right_below_negative_boundary"),
    "wrong_positive_branch": ("{ return false; }", "{ return true; }", "right_above_positive_boundary"),
    "include_self": ("var j = i + 1;", "var j = i;", "single_negative"),
    "skip_last_column": ("while j < n", "while j < n - 1", "one_above_double"),
    "replace_first_with_last": ("if count == 0", "if count >= 0", "lex_first_right"),
    "reverse_comparison": ("x > 2 * y", "y > 2 * x", "one_above_double"),
    "reject_cap": ("if n > 64", "if n >= 64", "max_all_pairs"),
    "allow_one_extra": ("if n > 64", "if n > 65", "oversize"),
}


def mutation_checks(compiler, reference):
    killed = {}
    for name, (old, new, case) in MUTANTS.items():
        if reference.count(old) != 1:
            raise ValueError(f"mutation anchor drift: {name}")
        xs = CURATED[case]
        observed, = invoke(compiler, reference.replace(old, new, 1), [xs])
        baseline = expected(xs)
        if observed == baseline:
            raise AssertionError(f"mutant survived: {name} ({case})")
        killed[name] = (case, baseline, observed)
    return killed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    binary_hash = authenticate(compiler, args.archive.resolve(strict=True))
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    curated = exact_rows(record)
    generated = systematic()
    for group in (curated, generated):
        for batch in batches(group):
            actual = invoke(compiler, record["reference"], batch)
            for xs, observed in zip(batch, actual, strict=True):
                want = expected(xs)
                if observed != want:
                    raise AssertionError(f"{xs!r}: {observed!r} != {want!r}")
    mutants = mutation_checks(compiler, record["reference"])
    print(f"Scarp v{VERSION} at {COMMIT}; official Linux x64 binary SHA-256 {binary_hash}")
    print(f"Verified {len(curated)} curated and {len(generated)} distinct systematic inputs.")
    for name, (case, want, got) in mutants.items():
        print(f"Rejected compiled mutant {name} by {case}: expected {want!r}, got {got!r}.")
    print(f"Rejected {len(mutants)} compiling, successful-output mutants.")


if __name__ == "__main__":
    main()
