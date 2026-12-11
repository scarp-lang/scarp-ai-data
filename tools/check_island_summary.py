"""Verify the release-pinned binary-grid island summary candidate."""
import argparse
import hashlib
from itertools import product
from pathlib import Path
import random
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from check_individual_batch import read
from check_individual_lookup import MIN, integer, require
from individual_quality import validate_learning


TASK = "binary-grid-island-summary"
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/individual/0.0.8-alpha.2" / f"{TASK}.json"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
VERSION = "0.0.8-alpha.2"
PIN = {
    "version": VERSION,
    "commit": COMMIT,
    "archive_url": f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/scarp-{VERSION}-x86_64-unknown-linux-gnu.tar.gz",
    "archive_sha256": "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71",
}
BINARY = "72dc607ea4ed6a56c13f12de8abc9cfbd6b902b0e9d7c53853e3553ccbbf3a3f"
SIGNATURE = ("pure funcra summarize_islands(cells: list<integer>, width: integer)"
             " -> result<tuple<integer, integer, integer, integer>, string>")
PROVENANCE = {
    "kind": "original_generated",
    "oracle": "tools/check_island_summary.py:summary",
    "syntax_references": [f"https://github.com/scarp-lang/scarp/blob/{COMMIT}/{name}" for name in (
        "docs/reference/values.md", "examples/persistent_list_updates.srp"
    )],
}


def summary(cells, width):
    """Use union-find and count shared sides, independently of the queue reference."""
    if not 1 <= width <= 8 or len(cells) > 64:
        return "shape"
    height, remainder = divmod(len(cells), width)
    if remainder or height > 8:
        return "shape"
    if any(cell not in (0, 1) for cell in cells):
        return "cell"
    lands = {divmod(index, width) for index, cell in enumerate(cells) if cell}
    parent = {coord: coord for coord in lands}

    def find(coord):
        while parent[coord] != coord:
            parent[coord] = parent[parent[coord]]
            coord = parent[coord]
        return coord

    shared = 0
    for row, col in lands:
        for adjacent in ((row + 1, col), (row, col + 1)):
            if adjacent in lands:
                shared += 1
                parent[find(adjacent)] = find((row, col))
    sizes, seeds = {}, {}
    for row, col in lands:
        root = find((row, col))
        index = row * width + col
        sizes[root] = sizes.get(root, 0) + 1
        seeds[root] = min(seeds.get(root, index), index)
    best_area = max(sizes.values(), default=0)
    best_seed = min((seeds[root] for root in sizes if sizes[root] == best_area), default=-1)
    return len(sizes), 4 * len(lands) - 2 * shared, best_area, best_seed


def output(result):
    if isinstance(result, str):
        return f"error {result}\n"
    return "ok " + " ".join(map(str, result)) + "\n"


def literal(value):
    return "(-9223372036854775807 - 1)" if value == MIN else str(value)


def harness(cells, width):
    grid = "[list: " + (", ".join(map(literal, cells)) if cells else "<integer>") + "]"
    return (
        f"bind input = {grid};\n"
        f"bind answer = summarize_islands(input, {literal(width)});\n"
        f"assert(input == {grid});\n"
        'match on answer { case Err(e) { print("error", e); }'
        ' case Ok(v) { print("ok", v[0], v[1], v[2], v[3]); } }\n'
    )


def audit(path=DATA):
    data = read(path)
    require(data["format"] == "scarp-individual-task/v1" and data["id"] == f"scarp-task-{TASK}", "task identity")
    require(data["signature"] == SIGNATURE and data["reference"].startswith(SIGNATURE + " {\n"), "typed reference")
    require(data["compiler"] == PIN and data["provenance"] == PROVENANCE, "exact compiler pin and provenance")
    require(data["license_status"] == "pending_review" and data["validation"] == {"status": "pending"}
            and data["intended_use"] == "curated_training_candidate", "promotion requires review")
    validate_learning(data)
    require(type(data["cases"]) is list and 0 < len(data["cases"]) <= 64, "curated case count")
    labels, seen = {}, set()
    for case in data["cases"]:
        require(type(case) is dict and set(case) == {"id", "arguments", "harness", "expected"}, "case layout")
        label = case["id"]
        require(type(label) is str and re.fullmatch("[a-z][a-z0-9_]*", label) and label not in labels, "case ID")
        args = case["arguments"]
        require(type(args) is dict and set(args) == {"cells", "width"}, "argument layout")
        require(type(args["cells"]) is list and len(args["cells"]) <= 65, "fixture grid limit")
        xs, width = tuple(map(integer, args["cells"])), integer(args["width"])
        key = (xs, width)
        require(key not in seen and case["harness"] == harness(*key), f"{label}: unique reproducible harness")
        expected = {"exit_code": 0, "stdout": output(summary(*key)), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{label}: oracle mismatch")
        labels[label] = key
        seen.add(key)
    required = {
        "empty": (0, 0, 0, -1), "land": (1, 4, 1, 0), "diagonal": (2, 8, 1, 0),
        "no_row_wrap": (2, 8, 1, 1), "ring": (1, 16, 8, 0), "solid_cap": (1, 32, 64, 0),
        "tie_two": (2, 12, 2, 0), "largest_later": (2, 12, 3, 3),
        "zero_width": "shape", "row_limit": "shape", "ragged_bad_cell": "shape", "invalid_high": "cell",
    }
    require(all(label in labels and summary(*labels[label]) == value for label, value in required.items()),
            "required contract boundary changed")
    return data, labels, seen


def domain():
    cases = set()
    for width, height in ((1, 8), (2, 4), (3, 3), (4, 2), (5, 2), (8, 1)):
        cases.update((cells, width) for cells in product((0, 1), repeat=width * height))
    rng = random.Random(419)
    for _ in range(640):
        width = rng.randint(1, 8)
        height = rng.randint(0, 8)
        density = rng.randint(0, 8)
        cells = tuple(int(rng.randrange(8) < density) for _ in range(width * height))
        cases.add((cells, width))
    for width in (-2, 0, 1, 2, 7, 8, 9):
        for size in range(10):
            cases.add(((0,) * size + (2,), width))
    return sorted(cases)


MUTANTS = (
    ("accept_negative_width", "negative_width", "width < 1", "width < -1"),
    ("ignore_height_cap", "row_limit", "n / width > 8", "n / width > 9"),
    ("reject_width_cap", "solid_cap", "or width > 8 or", "or width >= 8 or"),
    ("misreport_ragged_shape", "ragged_bad_cell", '::Err("shape");\n    }\n    var seen', '::Err("cell");\n    }\n    var seen'),
    ("accept_two", "invalid_high", "cells[i] != 1", "cells[i] > 2"),
    ("wrap_rows", "no_row_wrap", "column + 1 < width", "column + 1 <= width"),
    ("ignore_water_edges", "ring", "if cells[next] == 0 {\n                            perimeter += 1;", "if cells[next] == 0 {\n                            perimeter += 0;"),
    ("ignore_border", "land", "if next < 0 or next >= n {\n                        perimeter += 1;", "if next < 0 or next >= n {\n                        perimeter += 0;"),
    ("choose_latest_tie", "tie_two", "area > best_area", "area >= best_area"),
    ("ignore_later_larger", "largest_later", "if area > best_area", "if best_area == 0"),
    ("wrong_empty_seed", "empty", "var best_seed = -1", "var best_seed = 0"),
)


def attest(binary, archive):
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PIN["archive_sha256"], "official archive digest")
    with tarfile.open(archive, "r:gz") as pkg:
        matches = [m for m in pkg if m.isfile() and Path(m.name).name == "scarp"]
        require(len(matches) == 1, "unique compiler member")
        with pkg.extractfile(matches[0]) as member, binary.open("rb") as exe:
            require(hashlib.file_digest(member, "sha256").hexdigest() == BINARY, "archive member digest")
            require(hashlib.file_digest(exe, "sha256").hexdigest() == BINARY, "official executable digest")
    version = subprocess.run([str(binary), "--version"], capture_output=True, check=True, timeout=10)
    require(version.stdout == f"scarp {VERSION}\n".encode() and not version.stderr, "official compiler version")


def replay(binary, archive, data, labels, known):
    attest(binary, archive)
    reference = data["reference"] + "\n"
    rows = [key for key in domain() if key not in known]
    with TemporaryDirectory(prefix=f"scarp-{TASK}-") as work:
        source = Path(work) / "grid.srp"

        def run(program, *, batch=False):
            contents = program.encode()
            source.write_bytes(contents)
            for action in ("verify", "exec"):
                args = ["--max-steps", "4000000"] if batch and action == "exec" else []
                proc = subprocess.run([str(binary), action, *args, "--", str(source)], cwd=work,
                                      stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
                require(proc.returncode == 0 and not proc.stderr, f"{action} failure: {proc.stderr!r}")
                if action == "verify":
                    require(not proc.stdout, "unexpected verify output")
            require(source.read_bytes() == contents, "source changed")
            return proc.stdout.decode()

        for label, args in labels.items():
            require(run(reference + harness(*args)) == output(summary(*args)), f"{label}: actual CLI mismatch")
        for offset in range(0, len(rows), 12):
            definitions, calls, expected = [], [], []
            for i, args in enumerate(rows[offset:offset + 12], offset):
                name = f"grid_{i}"
                definitions.append(f'funcra {name}() -> unit {{\nprint("@{name}");\n{harness(*args)}}}\n')
                calls.append(f"{name}();\n")
                expected.append(f"@{name}\n{output(summary(*args))}")
            require(run(reference + "".join(definitions + calls), batch=True) == "".join(expected),
                    f"systematic CLI mismatch at {offset}")
        for name, label, original, replacement in MUTANTS:
            require(reference.count(original) == 1, f"{name}: ambiguous mutation")
            args = labels[label]
            mutated = reference.replace(original, replacement, 1)
            require(run(mutated + harness(*args)) != output(summary(*args)), f"{name}: mutant survived")
    print(f"{len(labels)} curated default-quota, {len(rows)} systematic, {len(MUTANTS)} compiling wrong-output mutants rejected")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if bool(args.compiler) != bool(args.archive):
        parser.error("supply both the compiler and its official archive")
    checked = audit()
    print(f"{len(checked[1])} curated records structurally checked")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), args.archive.resolve(strict=True), *checked)


if __name__ == "__main__":
    main()
