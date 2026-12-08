"""Qualify finite ternary word structure against independently sliced strings."""
import argparse
from itertools import product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "word-structure-alpha1"
FORMAT = "scarp-research-word-structure/v1"
ARITIES = {"borders": 2, "occurrences": 4, "period": 2, "rotation": 2}
PREFIX = "word-structure-"
MUTANTS = {
    "borders": [
        ("includes_improper_whole_word", "single", "while width < length", "while width <= length"),
        ("compares_against_shifted_suffix", "proper_border",
         "word, length - width, width", "word, length - width - 1, width"),
    ],
    "occurrences": [
        ("drops_final_position", "final_only", "offset + width <= length", "offset + width < length"),
        ("erases_prior_overlapping_hit", "overlapping", "mask += power(2, offset)", "mask = power(2, offset)"),
    ],
    "period": [
        ("requires_complete_blocks", "incomplete_period",
         "if pair_equal(word, 0, word, stride, length - stride)",
         "if length % stride == 0 and pair_equal(word, 0, word, stride, length - stride)"),
        ("loses_unit_period", "constant", "var stride = 1", "var stride = 2"),
    ],
    "rotation": [
        ("chooses_last_tie", "earliest_tie", "    return false;\n}", "    return true;\n}"),
        ("chooses_lexicographic_maximum", "not_original", "return a < b", "return a > b"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

def unpack(word, length):
    if not 0 <= length <= 5 or not 0 <= word < 3 ** length:
        return None
    letters = []
    for _ in range(length):
        word, symbol = divmod(word, 3)
        letters.append(str(symbol))
    return "".join(letters)

def packed(sequence):
    return sum(int(letter) * 3 ** i for i, letter in enumerate(sequence))

def expected(name, args):
    require(safe(name, args), "unsafe word invocation")
    word = unpack(*args[:2])
    if word is None:
        return "none"
    if name == "borders":
        answer = sum(1 << size for size in range(1, len(word))
                     if word.startswith(word[-size:]))
    elif name == "occurrences":
        pattern = unpack(*args[2:])
        if pattern is None:
            return "none"
        answer = sum(1 << i for i in range(len(word) + 1) if word.startswith(pattern, i))
    elif name == "period":
        answer = next((i for i in range(1, len(word) + 1) if word[i:] == word[:-i]), 0)
    else:
        rotation, i = min(((word[i:] + word[:i], i) for i in range(len(word))), default=("", 0))
        return f"some {i} {packed(rotation)}"
    return f"some {answer}"

def candidates(name):
    words = [(v, length) for length in range(6) for v in range(3 ** length)]
    invalid = [(-1, 2), (7, 1), (I64_MIN, 5), (I64_MAX, 5), (0, -1), (0, 6)]
    if name != "occurrences":
        return words + invalid
    small = [(v, length) for length in range(4) for v in range(3 ** length)]
    rng = Random(23891)
    pairs = list(product(small, small))
    pairs.extend((word, (0, 0)) for word in words)
    pairs.extend((word, word) for word in words)
    pairs.extend((rng.choice(words), rng.choice(words)) for _ in range(420))
    pairs.extend((bad, (0, 0)) for bad in invalid)
    pairs.extend(((0, 0), bad) for bad in invalid)
    return list(dict.fromkeys(a + b for a, b in pairs))

def harness(name, args, i):
    require(safe(name, args), "unsafe candidate")
    symbol = f"{PREFIX}{i}"
    fields = "v[0], v[1]" if name == "rotation" else "v"
    arguments = ", ".join(map(str, args))
    return (f"bind candidate_{i} = word_{name}({arguments});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         45, "word-structure", "scarp-word-structure-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.archive)
    encoded = json.dumps(report, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(encoded)
    print("report sha256:", sha256(encoded.encode()))

if __name__ == "__main__":
    main()
