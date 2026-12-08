"""Verify finite-state stream research candidates against the pinned Scarp release."""
import argparse
from functools import lru_cache
import itertools
import json
from pathlib import Path
import platform
import re
import tempfile

from scarp_research_batches import execute_rows
from scarp_research_release import (
    COMMIT, I64_MAX, I64_MIN, PIN, VERSION, extract_compiler, i64,
    parse_json, read_small, require, run_command, sha256,
)

FAMILY = Path(__file__).resolve().parents[1] / "research" / "dfa-alpha1"
ARITIES = {"run": 4, "prefixes": 3, "difference": 2}
BATCH_SIZE = 80
PREFIX = "scarp-dfa-"
MUTANTS = {
    "run": [
        ("reads_low_bits_first", "leading_zero", [("bits / powers[position]", "bits / powers[width - 1 - position]")]),
        ("rejects_last_descriptor", "all_encoded_bits", [("d < 64", "d < 63")]),
    ],
    "prefixes": [
        ("counts_empty_prefix", "empty_but_accepting", [
            ("var accepted = 0;", "var accepted = 0; if accepts_state(d, state) { accepted += 1; }"),
        ]),
        ("counts_final_only", "three_prefixes", [
            ("if accepts_state(d, state) { accepted += 1; }",
             "if position == 0 and accepts_state(d, state) { accepted += 1; }"),
        ]),
    ],
    "difference": [
        ("reverses_same_length_order", "lexical_tie", [
            ("var symbol = 0;", "var symbol = 1;"),
            ("while symbol < 2 {", "while symbol >= 0 {"),
            ("symbol += 1;", "symbol -= 1;"),
        ]),
        ("misses_empty_witness", "empty_witness", [
            ("if accepts_state(left, left_state) != accepts_state(right, right_state)",
             "if widths[pair] > 0 and (accepts_state(left, left_state) != accepts_state(right, right_state))"),
        ]),
    ],
}

def argument_ok(name, argument):
    return (name in ARITIES and type(argument) in (list, tuple) and len(argument) == ARITIES[name]
            and all(i64(value) for value in argument))

def descriptor_ok(d):
    return 0 <= d < 64

def word_ok(width, code):
    return 0 <= width <= 6 and 0 <= code < 1 << width

def transition_row(d):
    # A fixed six-character encoding yields transition and acceptance bits
    # without using the reference Scarp's division or modulo routine.
    table = format(d, "06b")[::-1]
    edges = dict(zip(itertools.product(range(2), "01"), map(int, table[:4])))
    accepting = {i for i, marker in enumerate(table[4:]) if marker == "1"}
    return edges, accepting

def symbols(width, code):
    return "" if width == 0 else format(code, f"0{width}b")

@lru_cache(maxsize=16384)
def observed(d, start, word):
    edges, allowed = transition_row(d)
    state = start
    for symbol in word:
        state = edges[state, symbol]
    return state, state in allowed

def reference_value(name, argument):
    require(argument_ok(name, argument), f"{name}: expected {ARITIES.get(name)} signed integers")
    if name == "difference":
        left, right = argument
        if not descriptor_ok(left) or not descriptor_ok(right):
            return "error invalid_descriptor"
        # The reference uses BFS over state pairs. Here enumerate all
        # binary words through the independent four-state path bound.
        for width in range(4):
            for code in range(1 << width):
                word = symbols(width, code)
                if observed(left, 0, word)[1] != observed(right, 0, word)[1]:
                    return f"witness {width} {code}"
        return "equivalent"
    if name == "run":
        d, start, width, code = argument
        if not descriptor_ok(d) or start not in (0, 1) or not word_ok(width, code):
            return "none"
        state, accepted = observed(d, start, symbols(width, code))
        return f"some {state} {str(accepted).lower()}"
    d, width, code = argument
    if not descriptor_ok(d) or not word_ok(width, code):
        return "none"
    word = symbols(width, code)
    # Re-run each prefix independently rather than accumulating in one pass.
    total = sum(observed(d, 0, word[:finish])[1] for finish in range(1, width + 1))
    return f"some {total}"

def harness(name, argument, i):
    require(argument_ok(name, argument), f"{name}: unsafe argument shape")
    result, label = f"value_{i}", f"{PREFIX}{i}"
    args = ", ".join(map(str, argument))
    bind = f"bind {result} = dfa_{name}({args});\n"
    if name == "difference":
        return (bind + f'match on {result} {{ case Err(e) {{ print("{label} error", e); }} '
                f'case Ok(v) {{ match on v {{ case None {{ print("{label} equivalent"); }} '
                f'case Some(pair) {{ print("{label} witness", pair[0], pair[1]); }} }} }} }}\n')
    payload = "answer[0], answer[1]" if name == "run" else "answer"
    return (bind + f'match on {result} {{ case None {{ print("{label} none"); }} '
            f'case Some(answer) {{ print("{label} some", {payload}); }} }}\n')

def candidate_cases(name):
    descriptors = range(64)
    invalid_d = [-1, 64, I64_MIN, I64_MAX]
    if name == "difference":
        return [*itertools.product(descriptors, repeat=2),
                *itertools.product(invalid_d, (0, 16, 38, 63)),
                *itertools.product((0, 16, 38, 63), invalid_d)]
    words = [(width, code) for width in range(5) for code in range(1 << width)]
    boundaries = [(5, 0), (5, 31), (6, 0), (6, 63), (0, 1), (-1, 0), (7, 0),
                  (2, 4), (2, -1), (I64_MIN, 0), (0, I64_MAX), (0, I64_MIN)]
    if name == "prefixes":
        return [(d, *word) for d in descriptors for word in words] + [
            (d, *word) for d in (0, 16, 38, 63) for word in boundaries
        ] + [(d, 2, 0) for d in invalid_d]
    return [(d, start, *word) for d in descriptors for start in (0, 1) for word in words] + [
        (d, start, *word) for d in (0, 16, 38, 63) for start in (0, 1) for word in boundaries
    ] + [(d, 0, 2, 0) for d in invalid_d] + [(38, start, 2, 0) for start in (-1, 2, I64_MIN, I64_MAX)]

def read_all(root=FAMILY):
    manifest_raw = read_small(root / "manifest.json")
    manifest = parse_json(manifest_raw.decode("utf-8"))
    require(manifest["format"] == "scarp-research-binary-dfa/v1", "format mismatch")
    require(manifest["candidate_status"] == "pending" and manifest["license_status"] == "pending_review",
            "candidate or license promotion")
    require(manifest["compiler"] == COMMIT, "compiler source pin mismatch")
    refs = manifest["syntax_references"]
    require(len(refs) >= 3 and len(refs) == len(set(refs)) and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", url
    ) and ".." not in url.split("/") for url in refs), "invalid pinned citations")
    common = read_small(root / "common.srp")
    input_hashes = {"manifest.json":sha256(manifest_raw), "common.srp":sha256(common)}
    tasks = manifest["tasks"]
    require(set(tasks) == set(ARITIES), "task set mismatch")
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"title", "contract", "invariant", "cases"}, f"{name}: task fields")
        require(all(type(task[field]) is str and task[field].strip()
                    for field in ("title", "contract", "invariant")), f"{name}: missing instructions")
        file = f"{name}.srp"
        program = read_small(root / file)
        input_hashes[file] = sha256(program)
        sources[name] = common.decode("utf-8") + "\n" + program.decode("utf-8")
        require(7 <= len(task["cases"]) <= 12, f"{name}: unexpected explicit case count")
        ids = set()
        arguments = set()
        for label, args, val in task["cases"]:
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in ids, f"{name}: label")
            ids.add(label)
            require(argument_ok(name, args), f"{name}: invalid fixture arguments")
            require(tuple(args) not in arguments, f"{name}: repeated fixture arguments")
            arguments.add(tuple(args))
            require(reference_value(name, args) == val, f"{name}/{label}: expected value mismatch")
    return tasks, sources, input_hashes

def execute_batch(binary, directory, name, batch, source):
    return execute_rows(binary, directory, name, batch, source, harness,
                        PREFIX, BATCH_SIZE, "dfa-batch.srp")

def compare(name, rows, values):
    require(len(rows) == len(values), f"{name}: row count")
    for position, (row, value) in enumerate(zip(rows, values)):
        want = reference_value(name, row)
        require(want == value, f"{name} row {position} with {row}: expected {want!r}, got {value!r}")

def mutate(program, edits):
    for before, after in edits:
        require(program.count(before) == 1, "mutation site drift or ambiguous replacement")
        program = program.replace(before, after)
    return program

def verify(archive, root=FAMILY):
    require(platform.system() == "Linux" and platform.machine() in ("AMD64", "x86_64"),
            "requires direct Linux x86-64")
    tasks, sources, hashes = read_all(root)
    result = {"format": "scarp-dfa-native-evidence/v1", "mode":"direct_linux_x86_64",
              "inputs": hashes, "compiler": PIN, "tasks": {}}
    with tempfile.TemporaryDirectory(prefix="scarp-dfa-candidates-") as temporary:
        work = Path(temporary)
        compiler, binary_metadata = extract_compiler(archive, work)
        version = run_command(compiler, ["--version"], work)
        require(version.returncode == 0 and not version.stderr
                and version.stdout.decode().strip() == f"scarp {VERSION}", "version smoke mismatch")
        result["executable"] = binary_metadata
        for name in sorted(tasks):
            cases = tasks[name]["cases"]
            source = sources[name]
            args = [item[1] for item in cases]
            explicit, identity = execute_batch(compiler, work, name, args, source)
            compare(name, args, explicit)
            generated = candidate_cases(name)
            witnessed = []
            for start in range(0, len(generated), BATCH_SIZE):
                batch = generated[start:start + BATCH_SIZE]
                output, evidence = execute_batch(compiler, work, name, batch, source)
                compare(name, batch, output)
                witnessed.append({"start": start, "count": len(batch), **evidence})
            killed = []
            by_id = {label: (argument, want) for label, argument, want in cases}
            for group, label, replacements in MUTANTS[name]:
                argument, want = by_id[label]
                output, evidence = execute_batch(
                    compiler, work, name, [argument], mutate(source, replacements)
                )
                require(output != [want], f"{name}/{group}: executable mutant survived {label}")
                killed.append({"mutant": group, "case_id": label, "actual": output[0],
                               "expected": want, **evidence})
            result["tasks"][name] = {"explicit": {"cases": len(args), **identity},
                                     "generated": {"cases": len(generated), "batches": witnessed},
                                     "behaviorally_rejected_mutants": killed}
    return result

def main():
    parsed = argparse.ArgumentParser(description=__doc__)
    parsed.add_argument("--archive", type=Path, required=True)
    parsed.add_argument("--report", type=Path, required=True)
    flags = parsed.parse_args()
    report = verify(flags.archive)
    content = json.dumps(report, indent=2, sort_keys=True) + "\n"
    with flags.report.open("x", encoding="utf-8") as file:
        file.write(content)
    for name, stats in report["tasks"].items():
        print(f"{name}: {stats['explicit']['cases']} explicit, {stats['generated']['cases']} generated, "
              f"{len(stats['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
