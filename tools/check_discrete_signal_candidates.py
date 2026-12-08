"""Qualify integer signal candidates against tuple-domain transforms."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "discrete-signal-alpha1"
FORMAT = "scarp-research-discrete-signal/v1"
PREFIX = "discrete-signal-"
ARITIES = {"alignment": 2, "convolution": 2, "haar": 1, "inverse": 4}
HAAR = ((1, 1, 1, 1), (1, 1, -1, -1), (1, -1, 0, 0), (0, 0, 1, -1))
MUTANTS = {
    "alignment": [
        ("prefers_worse_correlation", "unique_shift", "if score > best", "if score < best"),
        ("drops_equal_score", "every_shift", "if score == best", "if score > best"),
    ],
    "convolution": [
        ("reverses_the_wrong_side", "asymmetric", "shift + 4 - i", "shift + i"),
        ("omits_last_sample", "last_impulse", "while i < 4 {\n        bind other", "while i < 3 {\n        bind other"),
    ],
    "haar": [
        ("reverses_first_detail", "nonconstant", "x - y, z - w", "y - x, z - w"),
        ("uses_difference_in_total", "max", "first_sum + second_sum", "first_sum - second_sum"),
    ],
    "inverse": [
        ("accepts_nonintegral_details", "nonintegral_detail",
         "if (first + a) % 2 != 0 or (second + b) % 2 != 0", "if false"),
        ("swaps_second_pair", "second_pair", "64 * (z + 3) + 512 * (w + 3)",
         "64 * (w + 3) + 512 * (z + 3)"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

def samples(word):
    return tuple(word // 8 ** i % 8 - 3 for i in range(4))

def transform(sig):
    return tuple(sum(x * w for x, w in zip(sig, row)) for row in HAAR)

@lru_cache(maxsize=1)
def backwards():
    return {transform(samples(word)): word for word in range(4096)}

def expected(name, args):
    require(safe(name, args), "unsafe signal invocation")
    if name == "inverse":
        word = backwards().get(tuple(args))
        return "none" if word is None else f"some {word}"
    if not all(0 <= i < 4096 for i in args):
        return "none"
    a = samples(args[0])
    if name == "haar":
        return "some " + " ".join(map(str, transform(a)))
    b = samples(args[1])
    if name == "convolution":
        linear = [0] * 7
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                linear[i + j] += x * y
        folded = [sum(linear[i::4]) for i in range(4)]
        return "some " + " ".join(map(str, folded))
    distances = [sum((x-y)**2 for x, y in zip(a, b[i:] + b[:i])) for i in range(4)]
    smallest = min(distances)
    return f"some {smallest} {distances.count(smallest)} {distances.index(smallest)}"

def candidates(name):
    invalid = (I64_MIN, -1, 4096, I64_MAX)
    rng = Random(415844)
    if name == "inverse":
        states = list(backwards())
        states += [tuple(rng.randrange(-16, 17) for _ in range(4)) for _ in range(512)]
        states += [(0, 0, i, 0) for i in invalid]
        return list(dict.fromkeys(states))
    if name == "haar":
        return [(word,) for word in (*range(4096), *invalid)]
    witnesses = (0, 1, 7, 8, 63, 64, 511, 512, 1755, 1756, 2267, 4095)
    pairs = list(product(witnesses, repeat=2))
    pairs.extend((rng.randrange(4096), rng.randrange(4096)) for _ in range(850))
    pairs.extend((i, i) for i in range(0, 4096, 19))
    pairs.extend((i, 0) for i in invalid)
    pairs.extend((0, i) for i in invalid)
    return list(dict.fromkeys(pairs))

def harness(name, args, i):
    require(safe(name, args), "unsafe candidate")
    symbol = f"{PREFIX}{i}"
    params = ", ".join(map(str, args))
    fields = ("v" if name == "inverse" else "v[0], v[1], v[2]" if name == "alignment"
              else "v[0], v[1], v[2], v[3]")
    return (f"bind candidate_{i} = signal_{name}({params});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         24, "discrete-signal", "scarp-discrete-signal-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    evidence = verify(args.archive)
    encoded = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as output:
        output.write(encoded)
    print("report sha256:", sha256(encoded.encode()))

if __name__ == "__main__":
    main()
