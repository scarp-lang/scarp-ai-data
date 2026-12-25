"""Check original permutation candidates, locally, with the pinned Linux release."""
import argparse
import itertools
import json
from pathlib import Path
import platform
import re
import tempfile

from scarp_research_release import (
    COMMIT, I64_MAX, I64_MIN, PIN, VERSION, extract_compiler, i64,
    parse_json, read_small, require, run_command, sha256,
)

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "research" / "permutations-alpha1"
NAMES = {"compose", "unrank", "next", "inverse", "cycles"}
PERMUTATIONS = tuple(itertools.permutations(range(4)))
RANK = {value: index for index, value in enumerate(PERMUTATIONS)}
OUTPUT_PREFIX = "scarp-candidate-case-"

# All wrong implementations must compile and emit a wrong value on an explicit case.
MUTANTS = {
    "compose": [
        ("reverses_composition", "noncommutative", "left[right[source]]", "right[left[source]]"),
        ("copies_right_only", "noncommutative", "left[right[source]]", "right[source]"),
    ],
    "unrank": [
        ("drops_remainder", "last", "remaining %= blocks[pos];", "remaining = 0;"),
        ("drops_last", "last", "rank >= 24", "rank >= 23"),
    ],
    "next": [
        ("keeps_descending_suffix", "long_suffix", "var left = pivot + 1;", "var left = 3;"),
        ("wraps_terminal", "terminal", "Ok(new option<array<integer, 4>>::None())",
         "Ok(new option<array<integer, 4>>::Some(xs))"),
    ],
    "inverse": [
        ("copies_input", "three_cycle", "array_set(answer, xs[source], source)",
         "array_set(answer, source, xs[source])"),
        ("off_by_one", "identity", "array_set(answer, xs[source], source)",
         "array_set(answer, xs[source], (source + 1) % 4)"),
    ],
    "cycles": [
        ("drops_fixed_points", "fixed_points_only", "cycles += 1;",
         "if xs[start] != start { cycles += 1; }"),
        ("counts_nonrepresentatives", "one_cycle", "Some(cycles)", "Some(4 - cycles)"),
    ],
}

def four_integer_elements(row):
    return type(row) in (list, tuple) and len(row) == 4 and all(i64(value) for value in row)

def require_argument(name, argument):
    if name == "compose":
        require(type(argument) in (list, tuple) and len(argument) == 2
                and all(four_integer_elements(row) for row in argument),
                "compose: expected two arrays of four signed integers")
    elif name == "unrank":
        require(i64(argument), f"{name}: expected signed integer rank")
    else:
        require(four_integer_elements(argument), f"{name}: expected four signed integers")

def cycles_oracle(permutation):
    """Use undirected connectivity, not the reference's directed visitation."""
    classes = [{index} for index in range(4)]
    for before, after in enumerate(permutation):
        first = next(group for group in classes if before in group)
        second = next(group for group in classes if after in group)
        if first is not second:
            classes = [group for group in classes if group is not first and group is not second]
            classes.append(first | second)
    return len(classes)

def values_line(prefix, values):
    return prefix + " " + " ".join(map(str, values))

def expected(name, argument):
    require_argument(name, argument)
    if name == "unrank":
        return values_line("some", PERMUTATIONS[argument]) if 0 <= argument < 24 else "none"
    if name == "compose":
        left, right = map(tuple, argument)
        if left not in RANK or right not in RANK:
            return "none"
        # Compose graph-edge pairs by joining on the intermediate vertex.
        left_edges = tuple(enumerate(left))
        composed = [end for mid in right for start, end in left_edges if start == mid]
        return values_line("some", composed)
    permutation = tuple(argument)
    rank = RANK.get(permutation)
    if rank is None:
        return "error invalid_permutation" if name == "next" else "none"
    if name == "next":
        return values_line("next", PERMUTATIONS[rank + 1]) if rank < 23 else "last"
    if name == "inverse":
        return values_line("some", (permutation.index(value) for value in range(4)))
    if name == "cycles":
        return f"some {cycles_oracle(permutation)}"
    raise ValueError(f"unknown task {name}")

def read_family(directory=FAMILY):
    manifest_bytes = read_small(directory / "manifest.json")
    manifest = parse_json(manifest_bytes.decode("utf-8"))
    require(manifest["format"] == "scarp-research-permutation-family/v1", "dataset format mismatch")
    require(manifest["intended_use"] == "curated_training_candidate"
            and manifest["validation"] == {"status": "pending"}
            and manifest["license_status"] == "pending_review", "review gates changed")
    require(manifest["compiler"] == PIN, "compiler pin mismatch")
    references = manifest["syntax_references"]
    require(type(references) is list and len(set(references)) == len(references) >= 3
            and all(re.fullmatch(
                rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", url
            ) and ".." not in url.split("/") for url in references), "syntax citation identity")
    require(set(manifest["tasks"]) == NAMES, "task inventory mismatch")
    files = {"manifest.json": sha256(manifest_bytes)}
    sources = {}
    for name in sorted(NAMES):
        row = manifest["tasks"][name]
        require(set(row) == {"title", "contract", "reference", "dependencies", "explanation", "cases"},
                f"{name}: unexpected record fields")
        require(all(type(row[key]) is str and row[key].strip()
                    for key in ("title", "contract", "explanation")), f"{name}: required narrative")
        require(row["reference"] == f"{name}.srp"
                and row["dependencies"] == ([] if name == "unrank" else ["validate.srp"]),
                f"{name}: unexpected source references")
        cases = row["cases"]
        require(6 <= len(cases) <= 12, f"{name}: explicit case count")
        ids, args, lines = set(), set(), set()
        for case_id, argument, line in cases:
            require(re.fullmatch("[a-z][a-z0-9_]*", case_id) and case_id not in ids,
                    f"{name}: repeated or invalid case identifier")
            ids.add(case_id)
            key = json.dumps(argument)
            require(key not in args, f"{name}: duplicate argument")
            args.add(key)
            require(line == expected(name, argument), f"{name}/{case_id}: fixture oracle mismatch")
            lines.add(line)
        require(len(lines) >= 3 and any(line in lines for line in ("none", "error invalid_permutation")),
                f"{name}: missing informative observations")
        source_parts = []
        for file in [*row["dependencies"], row["reference"]]:
            source_bytes = read_small(directory / file)
            files[file] = sha256(source_bytes)
            source_parts.append(source_bytes.decode("utf-8"))
        sources[name] = "\n".join(source_parts)
    return manifest, sources, files

def harness(name, argument, index):
    require_argument(name, argument)
    prefix = f"{OUTPUT_PREFIX}{index}"
    def array_literal(row):
        return "[array: " + ", ".join(map(str, row)) + "]"
    if name == "unrank":
        literal = str(argument)
    elif name == "compose":
        literal = ", ".join(map(array_literal, argument))
    else:
        literal = array_literal(argument)
    body = [f"bind answer_{index} = permutation_{name}({literal});"]
    parts = ", ".join(f"p[{k}]" for k in range(4))
    if name == "next":
        body.append(f'match on answer_{index} {{ '
                    f'case Err(reason) {{ print("{prefix} error", reason); }} '
                    f'case Ok(value) {{ match on value {{ '
                    f'case None {{ print("{prefix} last"); }} '
                    f'case Some(p) {{ print("{prefix} next", {parts}); }} }} }} }}')
    else:
        payload = "n" if name == "cycles" else parts
        pattern = "n" if name == "cycles" else "p"
        body.append(f'match on answer_{index} {{ '
                    f'case None {{ print("{prefix} none"); }} '
                    f'case Some({pattern}) {{ print("{prefix} some", {payload}); }} }}')
    return "\n".join(body) + "\n"

def property_arguments(name):
    if name == "unrank":
        # Exhaust all canonical ranks and immediate invalid widths.
        return [*range(-2, 26), I64_MIN, I64_MAX]
    # Exhaust all arrays of four supported symbols, including all duplicate
    # patterns; then inject signed invalid values at every possible position.
    invalid = []
    for position, value in itertools.product(range(4), [-1, 4, I64_MIN, I64_MAX]):
        row = list(range(4))
        row[position] = value
        invalid.append(row)
    if name == "compose":
        identity = PERMUTATIONS[0]
        # Exercise every ordered pair and both operand-validation branches.
        return [*itertools.product(PERMUTATIONS, repeat=2),
                *((identity, item) for item in invalid),
                *((item, identity) for item in invalid)]
    return [*itertools.product(range(4), repeat=4), *invalid]

def run_batch(binary, directory, label, source, name, arguments):
    path = directory / f"{label}.srp"
    program = source + "\n" + "".join(harness(name, arg, i) for i, arg in enumerate(arguments))
    program_bytes = program.encode("utf-8")
    path.write_bytes(program_bytes)
    invocation = ["exec", "--max-steps", "1000000", "--max-prints", "512",
                  "--max-array-bytes", "2097152", "--", str(path)]
    result = run_command(binary, invocation, directory)
    require(result.returncode == 0 and not result.stderr,
            f"{label} not executable: exit {result.returncode} {result.stderr.decode('utf-8', 'replace')}")
    lines = result.stdout.decode("utf-8").splitlines(keepends=True)
    require(len(lines) == len(arguments), f"{label}: wrong output row count")
    values = []
    for i, line in enumerate(lines):
        prefix = f"{OUTPUT_PREFIX}{i} "
        require(line.startswith(prefix) and line.endswith("\n"), f"{label}: bad output row {i}")
        values.append(line[len(prefix):-1])
    return values, {"program_sha256": sha256(program_bytes), "stdout_sha256": sha256(result.stdout)}

def check_observations(name, arguments, actual):
    require(len(actual) == len(arguments), f"{name}: absent observations")
    for index, (argument, got) in enumerate(zip(arguments, actual)):
        want = expected(name, argument)
        require(got == want, f"{name}, case {index} input {argument}: expected {want!r}, got {got!r}")

def verify(archive, directory=FAMILY):
    require(platform.system() == "Linux" and platform.machine() in ("AMD64", "x86_64"),
            "direct verification requires Linux x86-64")
    manifest, sources, files = read_family(directory)
    report = {"format": "scarp-permutation-native-evidence/v1", "mode": "direct_linux_x86_64",
              "compiler": PIN, "inputs": files, "tasks": {}}
    with tempfile.TemporaryDirectory(prefix="scarp-permutation-proof-") as temp:
        work = Path(temp)
        binary, executable = extract_compiler(archive, work)
        version = run_command(binary, ["--version"], work)
        require(version.returncode == 0 and not version.stderr
                and version.stdout.decode("utf-8").strip() == f"scarp {VERSION}", "version smoke mismatch")
        report["executable"] = executable
        for name in sorted(NAMES):
            row = manifest["tasks"][name]
            source = sources[name]
            explicit_args = [argument for _, argument, _ in row["cases"]]
            actual, explicit = run_batch(binary, work, f"{name}-explicit", source, name, explicit_args)
            check_observations(name, explicit_args, actual)
            generated_args = property_arguments(name)
            generated = []
            for start in range(0, len(generated_args), 96):
                batch_args = generated_args[start:start + 96]
                generated_actual, evidence = run_batch(
                    binary, work, f"{name}-generated-{start}", source, name, batch_args
                )
                check_observations(name, batch_args, generated_actual)
                generated.append({"start": start, "cases": len(batch_args), **evidence})
            mutants = []
            by_id = {case_id: (argument, value) for case_id, argument, value in row["cases"]}
            for mutant_name, case_id, before, after in MUTANTS[name]:
                require(source.count(before) == 1, f"{name}/{mutant_name}: drifting mutation location")
                argument, declared = by_id[case_id]
                seen, evidence = run_batch(binary, work, f"{name}-{mutant_name}",
                                           source.replace(before, after), name, [argument])
                require(seen != [declared], f"{name}/{mutant_name}: mutant survived case {case_id}")
                mutants.append({"mutant": mutant_name, "case_id": case_id,
                                "actual": seen[0], "expected": declared, **evidence})
            report["tasks"][name] = {
                "explicit": {"cases": len(explicit_args), **explicit},
                "generated": {"cases": len(generated_args), "batches": generated},
                "behaviorally_rejected_mutants": mutants,
            }
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="checksum-pinned official tar.gz")
    parser.add_argument("--report", required=True, type=Path, help="new JSON report path")
    options = parser.parse_args()
    result = verify(options.archive)
    text = json.dumps(result, sort_keys=True, indent=2) + "\n"
    with options.report.open("x", encoding="utf-8") as new_report:
        new_report.write(text)
    for name, task in result["tasks"].items():
        print(f"{name}: {task['explicit']['cases']} explicit, {task['generated']['cases']} generated, "
              f"{len(task['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(text.encode('utf-8'))}")

if __name__ == "__main__":
    main()
