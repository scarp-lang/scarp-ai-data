"""Qualify the alpha.2 exact XOR-span task; live evidence requires a pinned archive."""
import argparse
from collections import defaultdict
import hashlib
from itertools import product
import json
from pathlib import Path, PurePosixPath
import random
import re
import subprocess
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/individual/0.0.8-alpha.2/xor-span-summary.json"
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
TARGET = "x86_64-unknown-linux-gnu"
ARCHIVE = f"scarp-{VERSION}-{TARGET}.tar.gz"
URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}"
SHA256 = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
PIN = {"version": VERSION, "commit": COMMIT, "archive_url": URL, "archive_sha256": SHA256}
SIGNATURE = ("pure funcra xor_span_summary(xs: list<integer>, target: integer)"
             " -> result<tuple<integer, integer, integer>, string>")
MINIMUM = -(1 << 63)
MAXIMUM = (1 << 63) - 1
MASK = (1 << 64) - 1
MAX_ARCHIVE = 32 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def signed_integer(value):
    return type(value) is int and MINIMUM <= value <= MAXIMUM


def oracle(xs, target):
    """Count equal-XOR pairs of prefix boundaries without enumerating spans.

    For each right boundary the most recent matching left boundary is shortest.
    Frequency supplies the count independently of that witness. Using unsigned
    low 64-bit words gives each signed bit pattern exactly one representation.
    """
    if len(xs) > 64:
        return "error length\n"
    frequency = defaultdict(int, {0: 1})
    most_recent = {0: 0}
    count = prefix = 0
    best = None
    for stop, value in enumerate(xs, 1):
        prefix ^= value & MASK
        needed = prefix ^ (target & MASK)
        count += frequency[needed]
        if needed in most_recent:
            start = most_recent[needed]
            candidate = (stop - start, start, stop)
            if best is None or candidate < best:
                best = candidate
        frequency[prefix] += 1
        most_recent[prefix] = stop
    start, stop = best[1:] if best is not None else (-1, -1)
    return f"ok {count} {start} {stop}\n"


def literal(xs):
    return "[list: " + (", ".join(map(str, xs)) if xs else "<integer>") + "]"


def harness(xs, target, index=None):
    bound = literal(xs)
    suffix = "" if index is None else f"_{index}"
    original, answer = "original" + suffix, "answer" + suffix
    return (f"bind {original} = {bound};\n"
            f"bind {answer} = xor_span_summary({original}, {target});\n"
            f"assert({original} == {bound});\n"
            f"match on {answer} {{ case Err(e) {{ print(\"error\", e); }} "
            'case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n')


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def check(record):
    require(record["format"] == "scarp-individual-task/v1", "task format")
    require(record["id"] == "scarp-task-xor-span-summary", "task identifier")
    require(record["compiler"] == PIN, "compiler coordinates")
    require(record["signature"] == SIGNATURE, "type signature")
    require(record["reference"].startswith(SIGNATURE + " {\n"), "reference signature")
    require(record["provenance"]["oracle"] == "tools/check_xor_span_summary.py:oracle", "oracle provenance")
    require(record["intended_use"] == "curated_training_candidate", "candidate designation")
    require(record["license_status"] == "pending_review", "licensing gate")
    require(record["validation"] == {"status": "pending"}, "validation gate")
    ids, args_seen, anchors = set(), set(), {}
    for case in record["cases"]:
        label = case["id"]
        require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in ids, "invalid or duplicate case id")
        ids.add(label)
        args = case["arguments"]
        require(set(args) == {"xs", "target"}, f"{label}: arguments")
        xs, target = args["xs"], args["target"]
        require(type(xs) is list and len(xs) <= 65 and all(map(signed_integer, xs)), f"{label}: list")
        require(signed_integer(target), f"{label}: target")
        key = tuple(xs), target
        require(key not in args_seen, f"{label}: duplicate arguments")
        args_seen.add(key)
        expected = oracle(xs, target)
        require(case["expected"] == {"exit_code": 0, "stdout": expected, "stderr": ""}
                and type(case["expected"]["exit_code"]) is int, f"{label}: expected output")
        require(case["harness"] == harness(xs, target), f"{label}: harness integrity")
        anchors[label] = (key, expected)
    required = {
        "empty_zero": (((), 0), "ok 0 -1 -1\n"),
        "single_min": (((MINIMUM,), MINIMUM), "ok 1 0 1\n"),
        "left_tie": (((5, 1, 5), 5), "ok 2 0 1\n"),
        "later_shorter": (((1, 2, 3), 3), "ok 2 2 3\n"),
        "max_count": (((0,) * 64, 0), "ok 2080 0 1\n"),
        "overlength": (((0,) * 65, 0), "error length\n"),
    }
    require(all(anchors.get(label) == anchor for label, anchor in required.items()), "boundary evidence")
    require(len(ids) >= 24, "insufficient curated cases")
    return args_seen


def systematic_cases():
    for size in range(6):
        for xs in product((-2, -1, 0, 1), repeat=size):
            for target in (-2, -1, 0, 1):
                yield xs, target
    rng = random.Random(0x579C)
    extreme = (MINIMUM, MINIMUM + 1, -2, -1, 0, 1, 2, MAXIMUM - 1, MAXIMUM)
    for size in (6, 7, 9, 16, 31, 32, 63, 64, 65):
        for iteration in range(23):
            xs = tuple(rng.choice(extreme) for _ in range(size))
            if iteration % 3 == 0:
                target = rng.choice(extreme)
            else:
                left = rng.randrange(size)
                stop = rng.randrange(left + 1, size + 1)
                target = 0
                for value in xs[left:stop]:
                    target ^= value
            yield xs, target


def download(destination):
    size = 0
    with urllib.request.urlopen(URL, timeout=30) as response, destination.open("wb") as out:
        while block := response.read(65536):
            size += len(block)
            require(size <= MAX_ARCHIVE, "oversized download")
            out.write(block)


def command(executable, *args, cwd):
    return subprocess.run([str(executable), *args], cwd=cwd, stdin=subprocess.DEVNULL,
                          text=True, capture_output=True, timeout=20, check=False)


def unpack_compiler(archive, root):
    require(0 < archive.stat().st_size <= MAX_ARCHIVE, "archive size")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    require(digest == SHA256, "archive digest")
    package = PurePosixPath(f"scarp-{VERSION}-{TARGET}")
    with tarfile.open(archive, "r:gz") as tar:
        exe, info = (tar.getmember(str(package / name)) for name in ("scarp", "BUILD-INFO.txt"))
        require(exe.isfile() and 0 < exe.size <= MAX_ARCHIVE, "invalid executable")
        require(info.isfile() and 0 < info.size <= 4096, "invalid build coordinates")
        labels = dict(line.split("=", 1) for line in tar.extractfile(info).read().decode().splitlines())
        require((labels.get("version"), labels.get("commit"), labels.get("target"), labels.get("working_tree"))
                == (VERSION, COMMIT, TARGET, "clean"), "pinned build coordinates")
        executable = root / "scarp"
        executable.write_bytes(tar.extractfile(exe).read())
    executable.chmod(0o700)
    probe = command(executable, "--version", cwd=root)
    require((probe.returncode, probe.stdout, probe.stderr) == (0, f"scarp {VERSION}\n", ""), "CLI version")
    return executable


def run_source(executable, root, code):
    program = root / "task.srp"
    program.write_text(code, encoding="utf-8")
    result = command(executable, "exec", str(program), cwd=root)
    require(result.returncode == 0 and not result.stderr, f"execution failed: {result.stderr}")
    return result.stdout


def run_curated(executable, root, reference, cases):
    for case in cases:
        actual = run_source(executable, root, reference + "\n" + case["harness"])
        require(actual == case["expected"]["stdout"], "curated mismatch: " + case["id"])


def run_generated(executable, root, reference, generated):
    ordered = sorted(generated)
    for offset in range(0, len(ordered), 30):
        batch = ordered[offset:offset + 30]
        programs = [harness(xs, target, index) for index, (xs, target) in enumerate(batch)]
        actual = run_source(executable, root, reference + "\n" + "\n".join(programs)).splitlines(keepends=True)
        expected = [oracle(xs, target) for xs, target in batch]
        require(len(actual) == len(expected), f"batch {offset}: result count")
        for arguments, found, wanted in zip(batch, actual, expected):
            require(found == wanted, f"generated mismatch at {arguments}: {found!r} != {wanted!r}")


def mutants(reference):
    rules = {
        "latest_tie": ("stop - start < best_length", "stop - start <= best_length"),
        "inclusive_output": ("best_stop = stop;", "best_stop = stop - 1;"),
        "singleton_only": ("combined = combined ^ xs[stop - 1];", "combined = xs[stop - 1];"),
        "or_not_xor": ("combined = combined ^ xs[stop - 1];", "combined = combined | xs[stop - 1];"),
        "early_limit": ("size > 64", "size >= 64"),
        "miss_prefix": ("if combined == target {", "if combined == target and start != 0 {"),
        "miss_end": ("if combined == target {", "if combined == target and stop != size {"),
        "empty_matches": ("var count = 0;", "var count = 0;\n    if target == 0 { count = size + 1; }"),
    }
    for label, (old, new) in rules.items():
        require(reference.count(old) == 1, f"mutant template drift: {label}")
        yield label, reference.replace(old, new, 1)


def reject_mutants(executable, root, reference, cases):
    for label, modified in mutants(reference):
        mismatch = None
        for case in cases:
            actual = run_source(executable, root, modified + "\n" + case["harness"])
            if actual != case["expected"]["stdout"]:
                mismatch = case["id"]
                break
        require(mismatch is not None, f"undetected mutant: {label}")
        print(f"compiling mutant {label}: rejected by {mismatch}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--archive", type=Path)
    mode.add_argument("--download", action="store_true")
    parser.add_argument("--systematic", action="store_true")
    args = parser.parse_args()
    if args.systematic and not (args.archive or args.download):
        parser.error("--systematic requires a pinned actual compiler")
    record = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    curated = check(record)
    print(f"Structural and independent oracle checks: {len(curated)} curated inputs")
    if not args.archive and not args.download:
        return
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = args.archive or root / ARCHIVE
        if args.download:
            download(archive)
        executable = unpack_compiler(archive, root)
        print(f"Verified {ARCHIVE}, SHA-256 {SHA256}, commit {COMMIT}")
        reference = record["reference"]
        run_curated(executable, root, reference, record["cases"])
        reject_mutants(executable, root, reference, record["cases"])
        print(f"Published Linux alpha.2: {len(curated)} curated fixtures executed separately")
        if args.systematic:
            generated = set(systematic_cases()) - curated
            run_generated(executable, root, reference, generated)
            print(f"Published Linux alpha.2: {len(generated)} additional distinct fixtures executed")


if __name__ == "__main__":
    main()
