"""Verify exact Boolean-lattice workflows with native Scarp alpha.1."""
import argparse
from itertools import product
import json
from pathlib import Path
import re

from scarp_research_evidence import replay_family
from scarp_research_release import COMMIT, I64_MAX, I64_MIN, i64, parse_json, read_small, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "subset-lattice-alpha1"
ARITY = {"zeta":1, "mobius":1, "disjoint":2, "union":2}
PREFIX = "scarp-lattice-"
LIMIT = 80
BOUNDS = {"zeta":1_000_000, "mobius":8_000_000, "disjoint":1_000_000, "union":1_000_000}
MUTANTS = {
    "zeta": [
        ("skips_second_bit_stage", "dense", "bit <<= 1;", "bit <<= 2;"),
        ("excludes_exact_input_limit", "exact_upper", "fits_lattice(values, 1000000)",
         "fits_lattice(values, 999999)"),
    ],
    "mobius": [
        ("uses_forward_instead_of_inverse", "signed", "subset_butterfly(sums, true)",
         "subset_butterfly(sums, false)"),
        ("reverses_subtraction_order", "signed", "answer[mask] - without", "without - answer[mask]"),
    ],
    "disjoint": [
        ("omits_empty_subset", "left_identity", "total += left[subset] * right[mask - subset];",
         "if subset != 0 { total += left[subset] * right[mask - subset]; }"),
        ("uses_same_subset_instead_of_complement", "signed", "right[mask - subset]", "right[subset]"),
    ],
    "union": [
        ("skips_inverse_transform", "dense", "subset_butterfly(products, true)", "products"),
        ("adds_transforms_instead_of_multiplying", "signed", "left_sums[mask] * right_sums[mask]",
         "left_sums[mask] + right_sums[mask]"),
    ],
}
FEATURES = ("red", "green", "blue")
STATES = tuple(frozenset(name for bit, name in enumerate(FEATURES) if mask & (1 << bit))
               for mask in range(8))
SUBSET_INDEX = {features: mask for mask, features in enumerate(STATES)}

def argument_shape(name, args):
    return (name in ARITY and type(args) in (tuple, list) and len(args) == ARITY[name] and all(
        type(values) in (tuple, list) and len(values) == 8 and all(i64(x) for x in values)
        for values in args
    ))

def transform(coefficients, inverse=False):
    return tuple(
        sum(value * ((-1) ** len(target - source) if inverse else 1)
            for source, value in zip(STATES, coefficients) if source <= target)
        for target in STATES
    )

def convolve(left, right, disjoint):
    result = [0] * len(STATES)
    for ((a, left_factor), (b, right_factor)) in product(zip(STATES, left), zip(STATES, right)):
        if not disjoint or a.isdisjoint(b):
            result[SUBSET_INDEX[a | b]] += left_factor * right_factor
    return tuple(result)

def expected_plain(name, args):
    require(argument_shape(name, args), f"{name}: malformed signed array inputs")
    if any(not -BOUNDS[name] <= cell <= BOUNDS[name] for array in args for cell in array):
        return "none"
    if name == "zeta":
        answer = transform(args[0])
    elif name == "mobius":
        answer = transform(args[0], inverse=True)
    else:
        answer = convolve(*args, name == "disjoint")
    return "some " + " ".join(map(str, answer))

def expected_with_aliases(name, args):
    return expected_plain(name, args) + "".join(" input " + " ".join(map(str, row)) for row in args)

def cases(name):
    limits = BOUNDS[name]
    unit_vectors = [tuple(int(i == j) for i in range(8)) for j in range(8)]
    signed_basis = [tuple(-cell for cell in row) for row in unit_vectors]
    dense = [(0,) * 8, (1,) * 8, (-1,) * 8, (limits,) * 8, (-limits,) * 8,
             tuple(-9 if k % 2 == 0 else 7 * k for k in range(8))]
    dense.extend(tuple(((seed + 11) * (cell + 1) ** 2) % 71 - 35 for cell in range(8))
                 for seed in range(12))
    invalid = [(val, 0, 0, 0, 0, 0, 0, 0) for val in (I64_MIN, -limits - 1, limits + 1, I64_MAX)]
    if ARITY[name] == 1:
        return sorted({(row,) for row in [*dense, *unit_vectors, *signed_basis, *invalid]})
    pairs = {*product(unit_vectors, unit_vectors), *product(dense[:6], dense),
             *product(signed_basis, [dense[-1], dense[3], dense[4]]),
             *((row, dense[-1]) for row in invalid), *((dense[-1], row) for row in invalid)}
    return sorted(pairs)

def harness(name, args, index):
    require(argument_shape(name, args), f"{name}: unsafe array arguments")
    bindings = [f"input_{index}_{j}" for j, _ in enumerate(args)]
    declarations = "".join(f"bind {key} = [array: {', '.join(map(str, row))}];\n"
                           for key, row in zip(bindings, args))
    suffix = ", ".join(field for key in bindings
                        for field in ['"input"', *(f"{key}[{i}]" for i in range(8))])
    label = f"{PREFIX}{index}"
    values = ", ".join(f"v[{i}]" for i in range(8))
    local = f"answer_{index}"
    return (declarations + f"bind {local} = lattice_{name}({', '.join(bindings)});\n"
            f'match on {local} {{ case None {{ print("{label} none", {suffix}); }} '
            f'case Some(v) {{ print("{label} some", {values}, {suffix}); }} }}\n')

def records(root=FAMILY):
    raw = read_small(root / "manifest.json")
    document = parse_json(raw.decode())
    require(document["format"] == "scarp-research-subset-lattice/v1"
            and document["intended_use"] == "curated_training_candidate", "candidate format")
    require(document["validation"] == {"status":"pending"} and document["license_status"] == "pending_review",
            "candidate review gate changed")
    require(document["compiler"] == COMMIT, "compiler source mismatch")
    references = document["syntax_references"]
    require(len(set(references)) == len(references) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", url
    ) and ".." not in url.split("/") for url in references), "unstable references")
    tasks = document["tasks"]
    require(set(tasks) == set(ARITY), "unexpected task inventory")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(raw), "common.srp":sha256(common)}
    sources = {}
    for name, record in tasks.items():
        require(set(record) == {"contract", "invariant", "cases"} and all(
            type(record[key]) is str and record[key].strip() for key in ("contract", "invariant")
        ), f"{name}: incomplete operation definition")
        file = f"{name}.srp"
        source = read_small(root / file)
        hashes[file] = sha256(source)
        sources[name] = common.decode() + "\n" + source.decode()
        labels, arguments = set(), set()
        require(6 <= len(record["cases"]) <= 12, f"{name}: unexpected case count")
        for label, args, value in record["cases"]:
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in labels, f"{name}: case label")
            labels.add(label)
            require(argument_shape(name, args), f"{name}: invalid argument shape")
            key = tuple(map(tuple, args))
            require(key not in arguments, f"{name}: repeated argument vector")
            arguments.add(key)
            require(expected_plain(name, args) == value, f"{name}/{label}: fixture drift")
    return tasks, sources, hashes

def verify(archive, root=FAMILY):
    return replay_family(archive, root, records, cases, expected_with_aliases, MUTANTS,
                         harness, PREFIX, LIMIT, "lattice", "scarp-subset-lattice-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    flags = parser.parse_args()
    evidence = verify(flags.archive)
    content = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with flags.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, result in evidence["tasks"].items():
        print(f"{name}: {result['explicit']['cases']} explicit, {result['generated']['cases']} generated, "
              f"{len(result['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
