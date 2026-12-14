"""Verify canonical prefix code workflow candidates on the official Scarp release."""
import argparse
from fractions import Fraction
from functools import lru_cache
import heapq
import itertools
import json
from pathlib import Path
import re

from scarp_research_evidence import replay_family
from scarp_research_release import COMMIT, I64_MAX, I64_MIN
from scarp_research_release import i64, parse_json, read_small, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "prefix-code-alpha1"
ARITY = {"lengths": 1, "book": 1, "encode": 2, "decode": 3}
MUTANTS = {
    "lengths": [
        ("unstable_equal_weight_tie", "all_zero_weights", "weights[current] < weights[best]",
         "weights[current] <= weights[best]"),
        ("merge_loses_second_weight", "uniform", "weights[first] + weights[second]", "weights[first]"),
    ],
    "book": [
        ("permutes_symbol_assignments", "uniform", "array_set(codes, symbol, cursor)",
         "array_set(codes, (symbol + 1) % 4, cursor)"),
        ("accepts_incomplete_kraft_sum", "too_few_leaves", "if leaves != 8", "if leaves > 8"),
    ],
    "encode": [
        ("fails_to_shift_prefix", "unequal", "(bits << size) | codes[symbol]", "bits | codes[symbol]"),
        ("rejects_last_symbol", "all_zero_bits", "symbol >= 4", "symbol >= 3"),
    ],
    "decode": [
        ("accepts_short_symbol_count", "truncated_after_match", "emitted != 4 or depth != 0", "depth != 0"),
        ("consumes_low_bits_first", "unequal", "(bits >>> position)", "(bits >>> (width - 1 - position))"),
    ],
}
LIMIT = 80
PREFIX = "scarp-prefix-"
LENGTH_TABLES = tuple(itertools.product(range(1, 4), repeat=4))
CODEBOOKS = tuple(xs for xs in LENGTH_TABLES if sum(Fraction(1, 2**n) for n in xs) == 1)

def vector(value):
    return type(value) in (list, tuple) and len(value) == 4 and all(i64(item) for item in value)

def valid_input(name, args):
    return (name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name]
            and vector(args[0])
            and (name != "encode" or vector(args[1]))
            and (name != "decode" or all(i64(n) for n in args[1:])))

def widths_oracle(weights):
    if any(not 0 <= weight <= 1_000_000 for weight in weights):
        return None
    queue = [(weight, idx, idx) for idx, weight in enumerate(weights)]
    heapq.heapify(queue)
    while len(queue) > 1:
        wa, ia, treea = heapq.heappop(queue)
        wb, ib, treeb = heapq.heappop(queue)
        heapq.heappush(queue, (wa + wb, min(ia, ib), (treea, treeb)))
    pending = [(queue[0][2], 0)]
    widths = [0] * 4
    while pending:
        node, depth = pending.pop()
        if isinstance(node, tuple):
            pending.extend((child, depth + 1) for child in node)
        else:
            widths[node] = depth
    winning_cost = sum(weight * width for weight, width in zip(weights, widths))
    require(winning_cost == min(sum(weight * width for weight, width in zip(weights, table))
                                 for table in CODEBOOKS), "non-optimal Huffman reference")
    return tuple(widths)

@lru_cache(maxsize=512)
def codebook_oracle(widths):
    if widths not in CODEBOOKS:
        return None
    given = {}
    # Choose the earliest available literal bit string instead of reproducing
    # the reference cursor shifts. Shorter codes reserve their descendants.
    for width, symbol in sorted(zip(widths, range(4))):
        for bits in itertools.product("01", repeat=width):
            word = "".join(bits)
            if all(not word.startswith(existing) for existing in given.values()):
                given[symbol] = word
                break
        else:
            raise ValueError("complete table has no unused code")
    return tuple(given[symbol] for symbol in range(4))

def encode_oracle(codes, message):
    if set(message) - set(range(4)):
        return None
    text = "".join(codes[symbol] for symbol in message)
    return len(text), int(text, 2)

def decode_oracle(codes, width, bits):
    if not 1 <= width <= 12 or not 0 <= bits < 1 << width:
        return None
    remaining = format(bits, f"0{width}b")
    answer = []
    while remaining:
        matches = [(idx, code) for idx, code in enumerate(codes) if remaining.startswith(code)]
        if len(matches) != 1 or len(answer) == 4:
            return None
        idx, code = matches[0]
        remaining = remaining[len(code):]
        answer.append(idx)
    return tuple(answer) if len(answer) == 4 else None

def prediction(name, args):
    require(valid_input(name, args), f"{name}: malformed signed integer input")
    if name == "lengths":
        return widths_oracle(args[0])
    codes = codebook_oracle(tuple(args[0]))
    if codes is None:
        return None
    if name == "book":
        return tuple(int(code, 2) for code in codes)
    if name == "encode":
        return encode_oracle(codes, args[1])
    return decode_oracle(codes, args[1], args[2])

def observation(value):
    return "none" if value is None else "some " + " ".join(map(str, value))

def harness(name, args, index):
    require(valid_input(name, args), f"{name}: arguments unsafe to interpolate")
    as_array = lambda values: "[array: " + ", ".join(map(str, values)) + "]"
    literals = [as_array(args[0])]
    if name == "encode":
        literals.append(as_array(args[1]))
    elif name == "decode":
        literals.extend(map(str, args[1:]))
    label = f"{PREFIX}{index}"
    local = f"answer_{index}"
    fields = ", ".join(f"v[{pos}]" for pos in range(2 if name == "encode" else 4))
    return (f"bind {local} = prefix_{name}({', '.join(literals)});\n"
            f'match on {local} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def generated(name):
    if name == "lengths":
        fields = itertools.product((0, 1, 2, 7, 1_000_000), repeat=4)
        return [(item,) for item in fields] + [((val, 0, 0, 0),)
                                                 for val in (I64_MIN, -1, 1_000_001, I64_MAX)]
    invalid = ((0, 2, 2, 2), (1, 1, 2, 3), (3, 3, 3, 3), (4, 2, 2, 2),
               (I64_MIN, 2, 2, 2), (I64_MAX, 2, 2, 2))
    if name == "book":
        return [(table,) for table in LENGTH_TABLES] + [(row,) for row in invalid if row not in LENGTH_TABLES]
    # All length tables see mixed/repeated symbols; the balanced table also
    # sees all possible four-symbol messages and exact leading zeros.
    messages = [(0, 0, 0, 0), (1, 1, 1, 1), (2, 2, 2, 2), (3, 3, 3, 3),
                *itertools.permutations(range(4)), (0, 0, 1, 3), (3, 3, 0, 0)]
    valid_frames = [(book, message) for book in CODEBOOKS for message in messages
                    if book != (2, 2, 2, 2)]
    valid_frames.extend(((2, 2, 2, 2), word) for word in itertools.product(range(4), repeat=4))
    if name == "encode":
        return [*valid_frames, *((table, (0, 1, 2, 3)) for table in invalid),
                *(((2, 2, 2, 2), (code, 1, 2, 3)) for code in (I64_MIN, -1, 4, I64_MAX))]
    frames = set()
    for book, message in valid_frames:
        encoded = encode_oracle(codebook_oracle(book), message)
        width, bits = encoded
        frames.add((book, width, bits))
        frames.add((book, width - 1, bits >> 1))
        if width < 12:
            frames.add((book, width + 1, bits << 1))
    frames.update((bad, 4, 0) for bad in invalid)
    frames.update(((2, 2, 2, 2), width, bits) for width, bits in (
        (0, 0), (I64_MIN, 0), (I64_MAX, 0), (13, 0), (1, 2), (7, I64_MIN), (7, I64_MAX)
    ))
    return sorted(frames)

def records(root=FAMILY):
    blob = read_small(root / "manifest.json")
    manifest = parse_json(blob.decode())
    require(manifest["format"] == "scarp-research-prefix-code/v1"
            and manifest["intended_use"] == "curated_training_candidate", "format/status")
    require(manifest["license_status"] == "pending_review" and manifest["validation"] == {"status":"pending"},
            "review gate")
    require(manifest["compiler"] == COMMIT, "compiler source pin")
    refs = manifest["syntax_references"]
    require(len(set(refs)) == len(refs) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", value
    ) and ".." not in value.split("/") for value in refs), "unpinned references")
    tasks = manifest["tasks"]
    require(set(ARITY) == set(tasks), "task inventory")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(blob), "common.srp":sha256(common)}
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"contract", "invariant", "cases"} and all(
            type(task[key]) is str and task[key].strip() for key in ("contract", "invariant")
        ), f"{name}: argument contract fields")
        file = f"{name}.srp"
        source = read_small(root / file)
        hashes[file] = sha256(source)
        prefix = "" if name == "lengths" else common.decode() + "\n"
        sources[name] = prefix + source.decode()
        labels, args_seen = set(), set()
        require(6 <= len(task["cases"]) <= 12, f"{name}: explicit case count")
        for label, args, want in task["cases"]:
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in labels, f"{name}: case id")
            labels.add(label)
            require(valid_input(name, args), f"{name}: argument shape")
            frozen = tuple(tuple(value) if type(value) is list else value for value in args)
            require(frozen not in args_seen, f"{name}: repeated arguments")
            args_seen.add(frozen)
            require(want == observation(prediction(name, args)), f"{name}/{label}: fixture drift")
    return tasks, sources, hashes

def replay(archive, root=FAMILY):
    return replay_family(archive, root, records, generated,
                         lambda name, args: observation(prediction(name, args)),
                         MUTANTS, harness, PREFIX, LIMIT, "prefix",
                         "scarp-prefix-code-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args()
    report = replay(options.archive)
    content = json.dumps(report, sort_keys=True, indent=2) + "\n"
    with options.report.open("x", encoding="utf-8") as file:
        file.write(content)
    for name, values in report["tasks"].items():
        print(f"{name}: {values['explicit']['cases']} explicit, {values['generated']['cases']} generated, "
              f"{len(values['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
