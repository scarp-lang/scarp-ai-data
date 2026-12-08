"""Check an extended Hamming code against a matrix-defined finite codebook."""
import argparse
from itertools import product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "ecc-alpha1"
ARITY = {"encode":1, "hard":1, "erasure":2, "weighted":2}
PREFIX = "scarp-ecc-"
LIMIT = 24
CHECK_ROWS = (0x55, 0x66, 0x78, 0xff)
SYSTEMATIC_COLUMNS = (2, 4, 5, 6)
OCTETS = range(256)
MUTANTS = {
    "encode": [
        ("drops_global_parity", "requires_global_check",
         "return ordinary | (parity(ordinary) << 7);", "return ordinary;"),
        ("maps_data_bit_to_wrong_position", "highest_payload",
         "(bit(data, 3) << 6);", "(bit(data, 3) << 5);"),
    ],
    "hard": [
        ("refuses_to_repair_global_parity", "global_bit_error",
         "if error == 0 { place = 7; }", "if error == 0 { place = 0; }"),
        ("reports_double_error_as_correctable", "double_bit_error",
         "Some((2, -1, -1))", "Some((1, -1, -1))"),
    ],
    "erasure": [
        ("treats_erased_as_known", "erased_corruption",
         "bind known = 255 ^ erased;", "bind known = 255;"),
        ("pretends_ambiguous_payload_is_unique", "fully_erased",
         "if count != 1 { chosen = -1; }", "if count == 0 { chosen = -1; }"),
    ],
    "weighted": [
        ("ignores_trusted_cost", "trust_changes_selected_code",
         "cost += 3;", "cost += 1;"),
        ("prefers_latest_on_tie", "all_equal_distance_tie",
         "if cost == best { count += 1; }", "if cost == best { count += 1; chosen = data; }"),
    ],
}

def weight(value):
    return bin(value).count("1")

def systematic(word):
    return sum(2 ** i for i, index in enumerate(SYSTEMATIC_COLUMNS) if word & 2 ** index)

CODEBOOK = {systematic(word): word for word in OCTETS if not any(weight(word & row) % 2 for row in CHECK_ROWS)}

def safe_arguments(name, args):
    return name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name] and all(i64(a) for a in args)

def oracle(name, args):
    require(safe_arguments(name, args), "malformed extended Hamming arguments")
    word, *extras = args
    if name == "encode":
        value = CODEBOOK.get(word)
        return None if value is None else (value,)
    if word not in OCTETS or any(value not in OCTETS for value in extras):
        return None
    if name == "hard":
        candidates = [(weight(word ^ code), data, word ^ code) for data, code in CODEBOOK.items()]
        distance, data, correction = min(candidates)
        if distance == 0:
            return 0, data, -1
        if distance == 1:
            return 1, data, correction.bit_length() - 1
        return 2, -1, -1
    mask, = extras
    if name == "erasure":
        survivors = [data for data, code in CODEBOOK.items() if all(
            (word >> i) % 2 == (code >> i) % 2 for i in range(8) if not mask & 2 ** i
        )]
        return len(survivors), survivors[0] if len(survivors) == 1 else -1
    candidates = [(sum(3 if mask & 2 ** i else 1 for i in range(8) if (word ^ code) & 2 ** i), data)
                  for data, code in CODEBOOK.items()]
    cost, first = min(candidates)
    return cost, sum(key == cost for key, _ in candidates), first

def expected(name, args):
    observed = oracle(name, args)
    return "none" if observed is None else "some " + " ".join(map(str, observed))

def candidates(name):
    if name in ("encode", "hard"):
        length = 16 if name == "encode" else 256
        return [(word,) for word in (*range(length), I64_MIN, -1, length, I64_MAX)]
    if name == "erasure":
        # All single/double erasure masks for every observed word plus larger
        # masks to distinguish nonexistence and ambiguity.
        masks = [mask for mask in OCTETS if weight(mask) <= 2 or mask in (15, 51, 85, 127, 170, 255)]
    else:
        masks = [0, 255, 15, 85, 127, 170, 240, *(2 ** i for i in range(8))]
    return list(product(OCTETS, masks)) + [
        args for invalid in (I64_MIN, -1, 256, I64_MAX) for args in ((invalid, 0), (0, invalid))
    ]

def harness(name, args, row):
    require(safe_arguments(name, args), "unsafe extended Hamming harness inputs")
    fields = {"encode":"v", "hard":"v[0], v[1], v[2]", "erasure":"v[0], v[1]",
              "weighted":"v[0], v[1], v[2]"}[name]
    label = f"{PREFIX}{row}"
    call = ", ".join(map(str, args))
    return (f"bind checked_{row} = ecc_{name}({call});\n"
            f'match on checked_{row} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def records(root=DIRECTORY):
    return load_manifest(root, "scarp-research-ecc/v1", safe_arguments, expected, MUTANTS)

def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness, PREFIX, LIMIT,
                         "ecc", "scarp-ecc-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    evidence = verify(args.archive)
    content = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, result in evidence["tasks"].items():
        print(f"{name}: {result['explicit']['cases']} explicit, {result['generated']['cases']} generated, "
              f"{len(result['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
