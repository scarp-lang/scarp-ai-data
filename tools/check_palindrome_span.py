"""Audit the longest palindrome span as a local Scarp alpha.2 candidate."""
import argparse
import hashlib
import io
import itertools
import json
from pathlib import Path, PurePosixPath
import random
import re
import subprocess
import tarfile
import tempfile
import urllib.request

from check_individual_lookup import integer, no_duplicates, require

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
ARCHIVE = f"scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz"
PIN = {
    "version": VERSION,
    "commit": COMMIT,
    "archive_url": f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
RECORD = ROOT / "datasets" / "individual" / VERSION / "longest-palindrome-span.json"
SLUG = "longest-palindrome-span"
SIGNATURE = "pure funcra palindrome_span(xs: list<integer>) -> result<tuple<integer, integer>, string>"
MAX_ARCHIVE = 32 * 1024 * 1024


def oracle(values):
    """Scan literal slices by decreasing length then position, not center expansion."""
    if len(values) > 64:
        return "error length\n"
    for length in range(len(values), 0, -1):
        for start in range(len(values) - length + 1):
            fragment = values[start:start + length]
            if fragment == fragment[::-1]:
                return f"ok {start} {length}\n"
    return "ok 0 0\n"


def harness(values):
    literal = "[list: " + (", ".join(map(str, values)) if values else "<integer>") + "]"
    return (f"bind original = {literal};\n"
            "bind answer = palindrome_span(original);\n"
            f"assert(original == {literal});\n"
            'match on answer { case Ok(pair) { print("ok", pair[0], pair[1]); } '
            'case Err(msg) { print("error", msg); } }\n')


def validate(record):
    require(record["format"] == "scarp-individual-task/v1", "record format")
    require(record["id"] == "scarp-task-" + SLUG, "record identity")
    require(record["intended_use"] == "curated_training_candidate", "candidate split")
    require(record["compiler"] == PIN, "compiler pin")
    require(record["license_status"] == "pending_review", "license gate")
    require(record["validation"] == {"status": "pending"}, "validation gate")
    require(record["signature"] == SIGNATURE and record["reference"].startswith(SIGNATURE + " {\n"),
            "reference signature")
    metadata = record["provenance"]
    require(metadata["kind"] == "original_generated", "provenance kind")
    require(metadata["oracle"] == "tools/check_palindrome_span.py:oracle", "oracle provenance")
    refs = metadata["syntax_references"]
    require(refs and all(f"/{COMMIT}/" in ref for ref in refs), "syntax references")
    require(len(record["cases"]) == 24, "curated case count")
    names, seen = set(), set()
    result = []
    for row in record["cases"]:
        name = row["id"]
        require(re.fullmatch(r"[a-z][a-z0-9_]*", name) and name not in names, "case id")
        names.add(name)
        args = row["arguments"]
        require(set(args) == {"xs"} and isinstance(args["xs"], list) and len(args["xs"]) <= 80,
                "case arguments")
        values = tuple(integer(v) for v in args["xs"])
        require(values not in seen, "duplicate arguments")
        seen.add(values)
        require(row["harness"] == harness(values), f"{name}: harness mismatch")
        expected = {"exit_code": 0, "stdout": oracle(values), "stderr": ""}
        require(type(row["expected"]["exit_code"]) is int and row["expected"] == expected,
                f"{name}: oracle mismatch")
        result.append(values)
    require(any(len(v) == 64 for v in seen) and any(len(v) == 65 for v in seen),
            "64/65 length boundary")
    return result


def systematic(exclude):
    seen = set(exclude)
    rng = random.Random(0x5CA2C03)
    exhaustive = itertools.chain.from_iterable(itertools.product((-1, 0, 1), repeat=n)
                                               for n in range(7))
    longer = (tuple(rng.choice((-2**63, -11, 0, 3, 2**63 - 1)) for _ in range(n))
              for n in range(7, 66) for _ in range(3))
    for values in itertools.chain(exhaustive, longer):
        if values not in seen:
            seen.add(values)
            yield values


def mutants(source):
    pairs = (
        ("latest_tie", "left < best_start", "left > best_start"),
        ("odd_only", "var right = (center + 1) / 2;", "var right = center / 2;"),
        ("even_only", "var left = center / 2;",
         "if center % 2 == 0 { continue; }\n        var left = center / 2;"),
        ("no_left_edge", "while left >= 0", "while left > 0"),
        ("no_right_edge", "right < n {", "right + 1 < n {"),
        ("short_length", "right - left + 1", "right - left"),
        ("limit_off_by_one", "n > 64", "n > 65"),
        ("ignore_mismatch", "if xs[left] != xs[right] { break; }",
         "if xs[left] != xs[right] { }"),
    )
    for name, before, after in pairs:
        require(source.count(before) == 1, f"{name}: missing unique mutation target")
        yield name, source.replace(before, after)


def download(archive):
    with urllib.request.urlopen(PIN["archive_url"], timeout=30) as src, archive.open("wb") as out:
        data = src.read(MAX_ARCHIVE + 1)
        require(len(data) <= MAX_ARCHIVE, "oversized release archive")
        out.write(data)


def pinned_binary(archive, temp):
    with archive.open("rb") as src:
        data = src.read(MAX_ARCHIVE + 1)
    require(len(data) <= MAX_ARCHIVE and hashlib.sha256(data).hexdigest() == PIN["archive_sha256"],
            "archive SHA-256 mismatch")
    binary = temp / "scarp"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        collected = {}
        for member in tar:
            name = PurePosixPath(member.name).name
            if name in {"scarp", "BUILD-INFO.txt"}:
                require(member.isfile() and name not in collected and 0 < member.size <= MAX_ARCHIVE,
                        "unexpected release file")
                with tar.extractfile(member) as file:
                    collected[name] = file.read(MAX_ARCHIVE + 1)
        require(set(collected) == {"scarp", "BUILD-INFO.txt"}, "missing release files")
        info = set(collected["BUILD-INFO.txt"].decode("utf-8").splitlines())
        require({f"version={VERSION}", f"commit={COMMIT}", "target=x86_64-unknown-linux-gnu",
                 "working_tree=clean"} <= info, "BUILD-INFO pin mismatch")
        binary.write_bytes(collected["scarp"])
    binary.chmod(0o755)
    version = subprocess.run([str(binary), "--version"], cwd=temp, capture_output=True,
                             text=True, timeout=15)
    require((version.returncode, version.stdout, version.stderr) == (0, f"scarp {VERSION}\n", ""),
            "compiler executable version")
    return binary


def execute(binary, temp, source, inputs):
    program = temp / "task.srp"
    scopes = "".join("{\n" + harness(values) + "}\n" for values in inputs)
    program.write_text(source + "\n" + scopes, encoding="utf-8")
    verified = subprocess.run([str(binary), "verify", str(program)], cwd=temp,
                              capture_output=True, text=True, timeout=20)
    require((verified.returncode, verified.stdout, verified.stderr) == (0, "", ""),
            f"static verification failed: {verified.stderr}")
    ran = subprocess.run([str(binary), "exec", str(program)], cwd=temp, capture_output=True,
                         text=True, timeout=20)
    require(ran.returncode == 0 and not ran.stderr, f"compiler execution failed: {ran.stderr}")
    require(len(ran.stdout.splitlines()) == len(inputs), "unexpected output row count")
    return ran.stdout


def verify_rows(binary, temp, source, rows, batch_size=32):
    for start in range(0, len(rows), batch_size):
        batch = rows[start:start + batch_size]
        actual = execute(binary, temp, source, batch)
        expected = "".join(oracle(values) for values in batch)
        require(actual == expected, f"output mismatch in row batch starting at {start}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--download", action="store_true")
    group.add_argument("--archive", type=Path)
    parser.add_argument("--systematic", action="store_true")
    args = parser.parse_args()
    record = json.loads(RECORD.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    curated = validate(record)
    source = record["reference"]
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        archive = args.archive or temp / ARCHIVE
        if args.download:
            download(archive)
        binary = pinned_binary(archive, temp)
        verify_rows(binary, temp, source, curated, batch_size=1)
        expected = "".join(oracle(values) for values in curated)
        killed = 0
        for name, altered in mutants(source):
            actual = "".join(execute(binary, temp, altered, [row]) for row in curated)
            require(actual != expected, f"mutant survived: {name}")
            killed += 1
        more = list(systematic(curated)) if args.systematic else []
        verify_rows(binary, temp, source, more)
        print(f"Compiler {VERSION} {COMMIT}; archive SHA-256 {PIN['archive_sha256']}")
        print(f"Passed {len(curated)} curated and {len(more)} additional compiler rows; "
              f"{killed} compiling behavioral mutants detected.")


if __name__ == "__main__":
    main()
