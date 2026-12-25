#!/usr/bin/env python3
"""Replay the bounded target grouping task against the official alpha.2 CLI."""
import argparse
from collections.abc import Iterable, Iterator
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "datasets/individual/0.0.8-alpha.2/target-group-swaps.json"
VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
ARCHIVE = f"scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz"
ARCHIVE_SHA = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
ARCHIVE_URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE}"
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1
LIMIT = 64
Input = tuple[tuple[int, ...], int]


def expected(xs: tuple[int, ...], target: int) -> str:
    """Independent enumeration of all candidate *linear* windows."""
    if len(xs) > LIMIT:
        return "error length\n"
    width = xs.count(target)
    if width == 0:
        return "ok 0 0 1\n"
    costs = [sum(x != target for x in xs[i : i + width])
             for i in range(len(xs) - width + 1)]
    optimum = min(costs)
    return f"ok {optimum} {costs.index(optimum)} {costs.count(optimum)}\n"


def harness(xs: tuple[int, ...], target: int) -> str:
    values = ", ".join(map(str, xs)) if xs else "<integer>"
    source = f"[list: {values}]"
    return (
        f"bind original = {source};\n"
        f"bind answer = group_target_swaps(original, {target});\n"
        f"assert(original == {source});\n"
        'match on answer { case Err(e) { print("error", e); } '
        'case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def parse_integer(value: object) -> int:
    if not isinstance(value, str) or re.fullmatch(r"0|-?[1-9][0-9]*", value) is None:
        raise ValueError("expected canonical decimal string")
    n = int(value)
    if not I64_MIN <= n <= I64_MAX:
        raise ValueError("value outside signed 64-bit range")
    return n


def curated(document: dict) -> list[tuple[str, Input]]:
    pin = {
        "version": VERSION, "commit": COMMIT,
        "archive_url": ARCHIVE_URL, "archive_sha256": ARCHIVE_SHA,
    }
    if document["compiler"] != pin:
        raise ValueError("record does not use the official alpha.2 pin")
    if document["license_status"] != "pending_review" or document["validation"] != {"status": "pending"}:
        raise ValueError("candidate must remain pending review and validation")
    ids: set[str] = set()
    cases: set[Input] = set()
    rows = []
    for row in document["cases"]:
        case_id, args = row["id"], row["arguments"]
        if not isinstance(case_id, str) or not case_id or case_id in ids:
            raise ValueError("invalid or duplicate case id")
        case = tuple(map(parse_integer, args["xs"])), parse_integer(args["target"])
        if case in cases:
            raise ValueError("duplicate curated input")
        if row["harness"] != harness(*case):
            raise ValueError(f"{case_id} harness drift")
        if row["expected"] != {"exit_code": 0, "stdout": expected(*case), "stderr": ""}:
            raise ValueError(f"{case_id} oracle drift")
        ids.add(case_id)
        cases.add(case)
        rows.append((case_id, case))
    return rows


def systematic() -> Iterator[Input]:
    for length in range(10):
        for xs in product((0, 1), repeat=length):
            for target in (0, 1):
                yield xs, target
    for length in range(7):
        for xs in product((I64_MIN, -9, I64_MAX), repeat=length):
            for target in (I64_MIN, -9, I64_MAX, 7):
                yield xs, target
    for length in (8, 14, 30, 63, 64, 65, 66):
        for p in (2, 3, 5, 7):
            for residue in range(p):
                xs = tuple(I64_MIN if i % p == residue else I64_MAX for i in range(length))
                for target in (I64_MIN, I64_MAX, 0):
                    yield xs, target
    for n in (63, 64, 65):
        for s in range(n + 1):
            for xs in ((1,) * s + (-1,) * (n - s), (-1,) * s + (1,) * (n - s)):
                for target in (-1, 1, 999):
                    yield xs, target


def check_package(binary: Path, archive: Path) -> None:
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("unexpected compiler archive checksum")
    folder = ARCHIVE.removesuffix(".tar.gz")
    with tarfile.open(archive, "r:gz") as tar:
        bin_record = tar.extractfile(f"{folder}/scarp")
        metadata_record = tar.extractfile(f"{folder}/BUILD-INFO.txt")
        if bin_record is None or metadata_record is None:
            raise ValueError("compiler package files are not regular entries")
        if bin_record.read() != binary.read_bytes():
            raise ValueError("executable differs from the verified archive")
        metadata = dict(line.split("=", 1) for line in metadata_record.read().decode().splitlines())
    if any(metadata[k] != value for k, value in {
        "version": VERSION, "commit": COMMIT, "target": "x86_64-unknown-linux-gnu",
        "working_tree": "clean",
    }.items()):
        raise ValueError("compiler package metadata does not match the pin")
    version = subprocess.run([str(binary), "--version"], capture_output=True, timeout=15, check=True)
    if version.stdout != f"scarp {VERSION}\n".encode() or version.stderr:
        raise ValueError("unexpected executable version output")


def batches(cases: Iterable[Input], size: int = 24) -> Iterator[list[Input]]:
    batch = []
    for case in cases:
        batch.append(case)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def invoke(binary: Path, path: Path, mode: str) -> bytes:
    child = subprocess.run([str(binary), mode, str(path)], capture_output=True, timeout=15)
    if child.returncode or child.stderr or (mode == "verify" and child.stdout):
        raise ValueError(f"{mode} exited {child.returncode}: {child.stderr!r}; {child.stdout!r}")
    return child.stdout


def run_batch(binary: Path, root: Path, reference: str, cases: list[Input]) -> bytes:
    path = root / "group.srp"
    blocks = "".join("{\n" + harness(*case) + "}\n" for case in cases)
    path.write_text(reference + blocks, encoding="utf-8", newline="\n")
    invoke(binary, path, "verify")
    return invoke(binary, path, "exec")


MUTATIONS = {
    "reject-exact-limit": ("if n > 64", "if n >= 64"),
    "omit-last-window": ("while start + width <= n", "while start + width < n"),
    "replace-earliest-on-tie": ("if missing < best", "if missing <= best"),
    "double-tie-count": ("ties += 1;", "ties += 2;"),
    "dont-reset-ties": ("            ties = 1;", "            ties = ties;"),
    "return-one-based-start": ("Ok((best, first, ties))", "Ok((best, first + 1, ties))"),
    "omit-incoming-update": ("if xs[start + width - 1] != target { missing += 1; }",
                            "if xs[start + width - 1] != target { missing += 0; }"),
    "no-empty-representative": ("Ok((0, 0, 1))", "Ok((0, 0, 0))"),
    "count-occupied-first": ("if xs[i] != target { missing += 1; }",
                             "if xs[i] == target { missing += 1; }"),
}


def replay(binary: Path, document: dict) -> tuple[int, int, dict[str, str]]:
    rows = curated(document)
    cases = [case for _, case in rows]
    additional = sorted(set(systematic()) - set(cases), key=lambda case: (len(case[0]), case))
    reference = document["reference"]
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        for batch in batches(cases + additional):
            actual = run_batch(binary, root, reference, batch)
            want = "".join(expected(*case) for case in batch).encode()
            if actual != want:
                raise ValueError(f"compiler replay mismatch: {batch!r}; {actual!r} != {want!r}")
        killed = {}
        for name, (old, new) in MUTATIONS.items():
            if reference.count(old) != 1:
                raise ValueError(f"ambiguous mutation: {name}")
            mutant = reference.replace(old, new)
            for case_id, case in rows:
                if run_batch(binary, root, mutant, [case]) != expected(*case).encode():
                    killed[name] = case_id
                    break
            else:
                raise ValueError(f"mutant survived: {name}")
    return len(cases), len(additional), killed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    check_package(compiler, args.archive)
    document = json.loads(DOCUMENT.read_text(encoding="utf-8"))
    c, s, killed = replay(compiler, document)
    print(f"{c} curated, {s} distinct systematic cases matched exact LF stdout with empty stderr.")
    for name, witness in killed.items():
        print(f"Rejected successful compiling mutant {name}: {witness}")


if __name__ == "__main__":
    main()
