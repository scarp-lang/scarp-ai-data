"""Replay immutable ownership-map candidates on pinned native Scarp."""
import argparse
import itertools
import json
from pathlib import Path
import platform
import re
import tempfile

from scarp_research_batches import execute_rows
from scarp_research_release import COMMIT, I64_MAX, I64_MIN, PIN, VERSION
from scarp_research_release import extract_compiler, i64, parse_json, read_small, require, run_command, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "space-map-alpha1"
ARITY = {"first_fit": 3, "release": 4, "move": 5, "stats": 1}
OWNERS = (1, 2, 3)
ALIGNMENTS = (1, 2, 4, 8)
WIDTH = 8
LIMIT = 112
PREFIX = "scarp-space-"
MAPS = (
    (0, 0, 0, 0, 0, 0, 0, 0), (1, 1, 1, 1, 1, 1, 1, 1),
    (0, 1, 0, 1, 0, 1, 0, 1), (1, 0, 2, 0, 3, 0, 1, 0),
    (0, 1, 1, 1, 0, 0, 0, 2), (0, 1, 1, 1, 0, 0, 0, 1),
    (2, 0, 0, 1, 0, 0, 1, 0), (0, 0, 1, 1, 1, 2, 0, 0),
    (0, 0, 2, 2, 2, 0, 0, 1), (0, 3, 3, 0, 0, 0, 0, 2),
    (1, 2, 3, 0, 1, 2, 3, 0), (3, 3, 3, 3, 3, 3, 3, 3),
)
MUTANTS = {
    "first_fit": [
        ("ignores_alignment", "skips_unaligned", "start += alignment;", "start += 1;"),
        ("skips_final_start", "last_position", "start <= 8 - width", "start < 8 - width"),
    ],
    "release": [
        ("checks_first_cell_only", "mixed_owners", "owns_span(cells, owner, start, width)",
         "owns_span(cells, owner, start, 1)"),
        ("fails_to_clear_last_cell", "partial_owned_run", "index < start + width",
         "index + 1 < start + width"),
    ],
    "move": [
        ("rejects_permitted_overlap", "sliding_right", "(index < source or index >= source + width)", "index >= 0"),
        ("treats_same_owner_as_free", "same_owner_other_block", "and cells[index] != 0",
         "and cells[index] != 0 and cells[index] != owner"),
    ],
    "stats": [
        ("skips_first_run", "all_free", "if current == 0", "if current == 0 and index > 0"),
        ("does_not_reset_run", "two_edges", "            current = 0;", "            current += 0;"),
    ],
}

def shape(name, args):
    return (name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name]
            and type(args[0]) in (list, tuple) and len(args[0]) == WIDTH
            and all(i64(value) for value in [*args[0], *args[1:]]))

def valid(cells):
    return all(0 <= value <= len(OWNERS) for value in cells)

def span(start, width):
    return 0 <= start < WIDTH and 1 <= width and start + width <= WIDTH

def row(values):
    return " ".join(map(str, values))

def expected(name, args):
    require(shape(name, args), f"{name}: invalid argument shape")
    original, *tail = args
    cells = tuple(original)
    if name == "stats":
        if not valid(cells):
            return "none"
        sizes = [len(list(run)) for occupied, run in itertools.groupby(cells, key=bool) if not occupied]
        return f"some {sum(sizes)} {max(sizes, default=0)} {len(sizes)}"
    if not valid(cells):
        return "error invalid"
    if name == "first_fit":
        width, alignment = tail
        if not 1 <= width <= WIDTH or alignment not in ALIGNMENTS:
            return "error invalid"
        # Zero-width lookahead enumerates overlapping zero-substrings,
        # independently of the reference's aligned scans.
        bits = "".join(map(str, cells))
        candidates = (m.start() for m in re.finditer(rf"(?=0{{{width}}})", bits))
        first = next((i for i in candidates if i % alignment == 0), None)
        return "none" if first is None else f"some {first}"
    owner, start, *rest = tail
    width = rest[-1]
    if owner not in OWNERS or not span(start, width):
        return "error invalid"
    target = set()
    if name == "move":
        dest = rest[0]
        if not span(dest, width):
            return "error invalid"
        target = set(range(dest, dest + width))
    source = set(range(start, start + width))
    by_owner = {index for index, tag in enumerate(cells) if tag == owner}
    if not source <= by_owner:
        return "error source_conflict"
    occupied = {index for index, tag in enumerate(cells) if tag != 0}
    if (target - source) & occupied:
        return "error destination_conflict"
    # One overlay expression, not clear-then-rewrite, is traversal-order independent.
    updated = [owner if i in target else 0 if i in source else value
               for i, value in enumerate(cells)]
    return "ok " + row(updated)

def expected_alias(name, args):
    if name not in ("release", "move"):
        return expected(name, args)
    return expected(name, args) + " alias " + row(args[0])

def harness(name, args, index):
    require(shape(name, args), f"{name}: unsafe argument shape")
    block = f"block_{index}"
    label = f"{PREFIX}{index}"
    declaration = f"bind {block} = [array: " + ", ".join(map(str, args[0])) + "];\n"
    call = ", ".join([block, *map(str, args[1:])])
    answer = f"answer_{index}"
    declare = declaration + f"bind {answer} = space_{name}({call});\n"
    if name == "stats":
        return (declare + f'match on {answer} {{ case None {{ print("{label} none"); }} '
                f'case Some(v) {{ print("{label} some", v[0], v[1], v[2]); }} }}\n')
    if name == "first_fit":
        return (declare + f'match on {answer} {{ case Err(e) {{ print("{label} error", e); }} '
                f'case Ok(o) {{ match on o {{ case None {{ print("{label} none"); }} '
                f'case Some(v) {{ print("{label} some", v); }} }} }} }}\n')
    alias = ", ".join(f"{block}[{i}]" for i in range(WIDTH))
    payload = ", ".join(f"v[{i}]" for i in range(WIDTH))
    return (declare + f'match on {answer} {{ case Err(e) {{ print("{label} error", e, "alias", {alias}); }} '
            f'case Ok(v) {{ print("{label} ok", {payload}, "alias", {alias}); }} }}\n')

def generated(name):
    bad = [
        (tag, *([0] * 7))
        for tag in (I64_MIN, -1, 4, I64_MAX)
    ]
    if name == "stats":
        # All binary occupied/free layouts plus a few valid multi-owner maps.
        return sorted({(item,) for item in itertools.product((0, 1), repeat=WIDTH)}
                      | {(item,) for item in [*MAPS, *bad]})
    if name == "first_fit":
        return [(m, width, step) for m, width, step in itertools.product(MAPS, range(1, 9), ALIGNMENTS)] + [
            (bad_map, 1, 1) for bad_map in bad
        ] + [(MAPS[0], width, align) for width, align in (
            (0, 1), (9, 1), (1, 0), (1, 3), (I64_MIN, 1), (1, I64_MAX)
        )]
    edge = (I64_MIN, -1, 8, I64_MAX)
    if name == "release":
        legal_shape = itertools.product(MAPS, OWNERS, (0, 1, 3, 5, 7), (1, 2, 4))
        return [*legal_shape, *((m, 1, 0, 1) for m in bad),
                *((MAPS[1], 1, start, 1) for start in edge),
                *((MAPS[1], 1, 0, width) for width in edge if width != 8),
                *((MAPS[1], owner, 0, 1) for owner in (0, 4, I64_MAX))]
    return [*itertools.product(MAPS[:10], (1, 2, 3), (0, 1, 3, 6), (0, 2, 4, 6), (1, 2, 3)),
            *((m, 1, 0, 1, 1) for m in bad),
            *((MAPS[1], 1, start, 1, 1) for start in edge),
            *((MAPS[1], 1, 0, end, 1) for end in edge),
            *((MAPS[1], 1, 0, 1, width) for width in edge if width != 8)]

def records(root=FAMILY):
    document = read_small(root / "manifest.json")
    manifest = parse_json(document.decode())
    require(manifest["format"] == "scarp-research-space-map/v1"
            and manifest["intended_use"] == "curated_training_candidate", "candidate format")
    require(manifest["license_status"] == "pending_review" and manifest["validation"] == {"status":"pending"},
            "candidate or licensing gate")
    require(manifest["compiler"] == COMMIT, "compiler source mismatch")
    citations = manifest["syntax_references"]
    require(len(citations) == len(set(citations)) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", url
    ) and ".." not in url.split("/") for url in citations), "unexpected syntax sources")
    common = read_small(root / "common.srp")
    inputs = {"manifest.json": sha256(document), "common.srp": sha256(common)}
    tasks = manifest["tasks"]
    require(set(tasks) == set(ARITY), "task inventory")
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"goal", "contract", "cases"}
                and all(type(task[key]) is str and task[key].strip() for key in ("goal", "contract")),
                f"{name}: record schema")
        require(6 <= len(task["cases"]) <= 12, f"{name}: explicit samples")
        path = f"{name}.srp"
        source = read_small(root / path)
        inputs[path] = sha256(source)
        sources[name] = common.decode() + "\n" + source.decode()
        labels, arguments = set(), set()
        for label, args, output in task["cases"]:
            require(re.fullmatch("[a-z][a-z0-9_]*", label) and label not in labels, f"{name}: case label")
            labels.add(label)
            require(shape(name, args), f"{name}: case input")
            frozen = (tuple(args[0]), *args[1:])
            require(frozen not in arguments, f"{name}: repeated argument")
            arguments.add(frozen)
            require(output == expected(name, args), f"{name}/{label}: declared result mismatch")
    return tasks, sources, inputs

def check_outputs(name, args, observed):
    require(len(args) == len(observed), f"{name}: row count")
    for argument, got in zip(args, observed):
        reference = expected_alias(name, argument)
        require(got == reference, f"{name} {argument}: expected {reference!r}, got {got!r}")

def run(binary, work, name, source, args):
    return execute_rows(binary, work, name, args, source, harness,
                        PREFIX, LIMIT, "space-batch.srp")

def verify(archive, root=FAMILY):
    require(platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64"),
            "expected direct Linux x86-64")
    tasks, sources, hashes = records(root)
    evidence = {"format":"scarp-space-map-native-evidence/v1", "mode":"direct_linux_x86_64",
                "compiler":PIN, "inputs":hashes, "tasks":{}}
    with tempfile.TemporaryDirectory(prefix="scarp-space-proof-") as temporary:
        work = Path(temporary)
        compiler, identity = extract_compiler(archive, work)
        version = run_command(compiler, ["--version"], work)
        require(version.returncode == 0 and not version.stderr
                and version.stdout.decode().strip() == f"scarp {VERSION}", "version smoke check")
        evidence["executable"] = identity
        for name in sorted(tasks):
            source = sources[name]
            cases = tasks[name]["cases"]
            args = [case[1] for case in cases]
            observed, explicit = run(compiler, work, name, source, args)
            check_outputs(name, args, observed)
            rows = generated(name)
            batches = []
            for offset in range(0, len(rows), LIMIT):
                part = rows[offset:offset + LIMIT]
                observed, identity = run(compiler, work, name, source, part)
                check_outputs(name, part, observed)
                batches.append({"start":offset, "count":len(part), **identity})
            fixtures = {label: argument for label, argument, _ in cases}
            rejected = []
            for mutant, label, before, after in MUTANTS[name]:
                require(source.count(before) == 1, f"{name}/{mutant}: ambiguous edit site")
                args = fixtures[label]
                observed, identity = run(compiler, work, name, source.replace(before, after), [args])
                reference = expected_alias(name, args)
                require(observed != [reference], f"{name}/{mutant}: mutant survived")
                rejected.append({"mutant":mutant, "case_id":label, "actual":observed[0],
                                 "expected":reference, **identity})
            evidence["tasks"][name] = {"explicit":{"cases":len(cases), **explicit},
                                       "generated":{"cases":len(rows), "batches":batches},
                                       "behaviorally_rejected_mutants":rejected}
    return evidence

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    proof = verify(args.archive)
    content = json.dumps(proof, indent=2, sort_keys=True) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(content)
    for name, result in proof["tasks"].items():
        print(f"{name}: {result['explicit']['cases']} explicit, {result['generated']['cases']} generated, "
              f"{len(result['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
