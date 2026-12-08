"""Direct offline verification of packed integer telemetry candidates."""
import argparse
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

FAMILY = Path(__file__).resolve().parents[1] / "research" / "telemetry-word-alpha1"
ARITY = {"pack": 4, "unpack": 1, "edit": 2, "order": 2}
PREFIX = "scarp-telemetry-"
LIMIT = 224
WORD_MAX = 2**32 - 1
ENDPOINT_FIELDS = (
    (0, 1, 511, 512, 1022, 1023),
    (0, 1, 2, 3),
    (-2048, -2047, -137, -1, 0, 1, 2046, 2047),
    (0, 1, 127, 128, 254, 255),
)
FIXTURE_FIELDS = tuple(itertools.product(*ENDPOINT_FIELDS))
MUTANTS = {
    "pack": [
        ("overlaps_quality", "mixed", "to_u32(quality) << 20", "to_u32(quality) << 19"),
        ("negative_offset", "signed_lower", "delta + 4096", "delta + 4095"),
    ],
    "unpack": [
        ("reads_unsigned_delta", "signed_lower", "delta >= 2048", "delta > 4095"),
        ("drops_sequence_high_bit", "unsigned_boundary", "word & to_u32(255)", "word & to_u32(127)"),
    ],
    "edit": [
        ("does_not_clear_delta", "erases_ones", "to_u32(raw) & to_u32(4293918975)", "to_u32(raw)"),
        ("off_by_one_field_offset", "zero_to_negative", "delta_word(replacement) << 8",
         "delta_word(replacement) << 9"),
    ],
    "order": [
        ("inverts_wrapping_subtraction", "wraps_forward", "wrapping_sub(to_u8(next), to_u8(old))",
         "wrapping_sub(to_u8(old), to_u8(next))"),
        ("shifts_ambiguity_boundary", "half_turn", "advance == to_u8(128)", "advance == to_u8(127)"),
    ],
}

def validates(name, args):
    return (name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name]
            and all(i64(value) for value in args))

def pack_oracle(channel, quality, delta, sequence):
    # Assemble textual, field-width bit groups; derive the signed word via
    # Python's signed byte conversion rather than using Scarp's shift/mask code.
    delta_bits = format(int.from_bytes(delta.to_bytes(2, "big", signed=True), "big"), "016b")[4:]
    fields = f"{channel:010b}{quality:02b}{delta_bits}{sequence:08b}"
    assert len(fields) == 32
    return int(fields, 2)

def unpack_oracle(word):
    fields = format(word, "032b")
    delta_bits = fields[12:24]
    extended = delta_bits[0] * 4 + delta_bits
    delta = int.from_bytes(int(extended, 2).to_bytes(2, "big"), "big", signed=True)
    return int(fields[:10], 2), int(fields[10:12], 2), delta, int(fields[24:], 2)

def expected(name, args):
    require(validates(name, args), f"{name}: malformed signed integer arguments")
    if name == "pack":
        bounds = ((0, 1023), (0, 3), (-2048, 2047), (0, 255))
        if any(not low <= value <= high for value, (low, high) in zip(args, bounds)):
            return "none"
        return f"some {pack_oracle(*args)}"
    if name == "unpack":
        raw, = args
        if not 0 <= raw <= WORD_MAX:
            return "none"
        return "some " + " ".join(map(str, unpack_oracle(raw)))
    if name == "edit":
        raw, value = args
        if not 0 <= raw <= WORD_MAX or not -2048 <= value <= 2047:
            return "none"
        channel, quality, _, sequence = unpack_oracle(raw)
        return f"some {pack_oracle(channel, quality, value, sequence)}"
    old, current = args
    if not 0 <= old < 256 or not 0 <= current < 256:
        return "none"
    if old == current:
        return "some equal"
    # Compare both canonical directed arcs; avoid duplicating the wrapped
    # subtraction in the reference. Equal nonzero arcs are ambiguous.
    forward = (256 + current - old) % 256
    backward = (256 + old - current) % 256
    if forward == backward:
        return "some ambiguous"
    return "some ahead" if forward < backward else "some behind"

def case_rows(name):
    bad = (I64_MIN, -1, 2**32, I64_MAX)
    if name == "order":
        return [*itertools.product(range(256), repeat=2),
                *itertools.product((I64_MIN, -1, 256, I64_MAX), (0, 255)),
                *itertools.product((0, 255), (I64_MIN, -1, 256, I64_MAX))]
    if name == "pack":
        invalid = []
        bounds = ((0, 1023), (0, 3), (-2048, 2047), (0, 255))
        for index, (low, high) in enumerate(bounds):
            for edge in (I64_MIN, low - 1, high + 1, I64_MAX):
                args = [683, 2, -137, 90]
                args[index] = edge
                invalid.append(tuple(args))
        return [*FIXTURE_FIELDS, *invalid]
    wires = tuple(pack_oracle(*fields) for fields in FIXTURE_FIELDS)
    if name == "unpack":
        # Include every solitary set and clear bit, not only sample fields.
        bit_edge_patterns = [*(1 << i for i in range(32)),
                             *(WORD_MAX - (1 << i) for i in range(32))]
        return [(word,) for word in sorted(set((*wires, *bit_edge_patterns, *bad)))]
    deltas = (-2048, -1, 0, 2047)
    return [*itertools.product(wires, deltas), *((word, 0) for word in bad),
            *((0, val) for val in (I64_MIN, -2049, 2048, I64_MAX))]

def harness(name, args, index):
    require(validates(name, args), f"{name}: unsafe argument shape")
    joined = ", ".join(map(str, args))
    symbol = f"answer_{index}"
    label = f"{PREFIX}{index}"
    fields = ", ".join(f"payload[{pos}]" for pos in range(4)) if name == "unpack" else "payload"
    return (f"bind {symbol} = telemetry_{name}({joined});\n"
            f'match on {symbol} {{ case None {{ print("{label} none"); }} '
            f'case Some(payload) {{ print("{label} some", {fields}); }} }}\n')

def records(root=FAMILY):
    raw = read_small(root / "manifest.json")
    document = parse_json(raw.decode("utf-8"))
    require(document["format"] == "scarp-research-telemetry-word/v1"
            and document["intended_use"] == "curated_training_candidate", "candidate format")
    require(document["validation"] == {"status": "pending"} and document["license_status"] == "pending_review",
            "review flags may not be promoted")
    require(document["compiler"] == COMMIT, "compiler source identity")
    refs = document["syntax_references"]
    require(len(refs) == len(set(refs)) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", url
    ) and ".." not in url.split("/") for url in refs), "unstable source pin")
    require(set(document["tasks"]) == set(ARITY), "task inventory")
    validator = read_small(root / "validate.srp")
    inputs = {"manifest.json": sha256(raw), "validate.srp": sha256(validator)}
    common = validator.decode("utf-8") + "\n"
    tasks, sources = document["tasks"], {}
    for name, task in tasks.items():
        require(set(task) == {"goal", "invariant", "cases"}, f"{name}: wrong task fields")
        require(all(type(task[f]) is str and task[f].strip() for f in ("goal", "invariant")),
                f"{name}: missing explanation")
        file = f"{name}.srp"
        data = read_small(root / file)
        inputs[file] = sha256(data)
        sources[name] = common + data.decode("utf-8")
        require(6 <= len(task["cases"]) <= 12, f"{name}: wrong explicit case count")
        labels, unique_args = set(), set()
        for label, args, observation in task["cases"]:
            require(re.fullmatch("[a-z][a-z0-9_]*", label) and label not in labels, "invalid case id")
            labels.add(label)
            require(validates(name, args), "invalid fixture args")
            key = tuple(args)
            require(key not in unique_args, "duplicate fixture arguments")
            unique_args.add(key)
            require(expected(name, args) == observation, f"{name}/{label}: fixture drift")
    return tasks, sources, inputs

def run(binary, directory, name, source, args):
    return execute_rows(binary, directory, name, args, source, harness,
                        PREFIX, LIMIT, "telemetry-batch.srp")

def compare(name, args, outputs):
    require(len(args) == len(outputs), f"{name}: row count")
    for item, output in zip(args, outputs):
        want = expected(name, item)
        require(output == want, f"{name}/{item}: expected {want!r} got {output!r}")

def verify(archive, root=FAMILY):
    require(platform.system() == "Linux" and platform.machine() in ("AMD64", "x86_64"),
            "direct binary verification is Linux x86-64 only")
    tasks, sources, inputs = records(root)
    proof = {"format": "scarp-telemetry-native-evidence/v1", "mode": "direct_linux_x86_64",
             "compiler": PIN, "inputs": inputs, "tasks": {}}
    with tempfile.TemporaryDirectory(prefix="scarp-telemetry-candidates-") as temporary:
        work = Path(temporary)
        compiler, executable = extract_compiler(archive, work)
        version = run_command(compiler, ["--version"], work)
        require(version.returncode == 0 and not version.stderr
                and version.stdout.decode().strip() == f"scarp {VERSION}", "version smoke mismatch")
        proof["executable"] = executable
        for name in sorted(tasks):
            source = sources[name]
            cases = tasks[name]["cases"]
            arguments = [case[1] for case in cases]
            results, identity = run(compiler, work, name, source, arguments)
            compare(name, arguments, results)
            rows = case_rows(name)
            batches = []
            for start in range(0, len(rows), LIMIT):
                selection = rows[start:start + LIMIT]
                results, evidence = run(compiler, work, name, source, selection)
                compare(name, selection, results)
                batches.append({"start": start, "count": len(selection), **evidence})
            indexed = {label: (args, output) for label, args, output in cases}
            mutants = []
            for slug, label, before, after in MUTANTS[name]:
                require(source.count(before) == 1, f"{name}/{slug}: mutation drift")
                args, declared = indexed[label]
                observed, evidence = run(compiler, work, name, source.replace(before, after), [args])
                require(observed != [declared], f"{name}/{slug}: mutant not detected")
                mutants.append({"mutant": slug, "case_id": label, "expected": declared,
                                "actual": observed[0], **evidence})
            proof["tasks"][name] = {"explicit": {"cases": len(cases), **identity},
                                     "generated": {"cases": len(rows), "batches": batches},
                                     "behaviorally_rejected_mutants": mutants}
    return proof

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    content = json.dumps(verify(args.archive), indent=2, sort_keys=True) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(content)
    report = json.loads(content)
    for name, task in report["tasks"].items():
        print(f"{name}: {task['explicit']['cases']} explicit, {task['generated']['cases']} generated, "
              f"{len(task['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
