"""Qualify small impartial games against an exhaustive game-tree oracle."""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "impartial-games-alpha1"
FORMAT = "scarp-research-impartial-games/v1"
PREFIX = "impartial-games-"
ARITIES = {"nim": 3, "misere": 3, "subtraction": 3, "grundy": 1}
MOVES = {"subtraction": frozenset({1, 3, 4}), "nim": range(1, 9), "misere": range(1, 9)}
MUTANTS = {
    "nim": [
        ("leaves_final_heap_untouched", "only_last_heap", "while heap < 3", "while heap < 2"),
        ("overwrites_tie_choice", "several_wins", "if count == 0", "if count >= 0"),
    ],
    "misere": [
        ("treats_terminal_as_losing", "last_counter", "(a + b + c) % 2 == 1", "(a + b + c) % 2 == 0"),
        ("uses_normal_nim_for_misere", "last_large_heap",
         "return misere_losing(a, b, c);", "return nim_losing(a, b, c);"),
    ],
    "subtraction": [
        ("permits_removing_two", "only_heap_two", "remove == 3", "remove == 2"),
        ("forgets_remove_four", "only_heap_four", " or remove == 4", ""),
    ],
    "grundy": [
        ("forgets_zero_in_mex", "single", "while (visited & (1 << mex)) != 0", "while (visited & (1 << mex)) == 0 and mex < 3"),
        ("disallows_first_move", "single", "return remove == 1 or", "return remove == 2 or"),
    ],
}

def safe(name, args):
    return (name in ARITIES and isinstance(args, (tuple, list))
            and len(args) == ARITIES[name] and all(i64(x) for x in args))

def moves(name, heaps):
    for i, original in enumerate(heaps):
        for remaining in range(original):
            if original - remaining in MOVES[name]:
                yield (i, remaining), heaps[:i] + (remaining,) + heaps[i + 1:]

@lru_cache(maxsize=2500)
def winning(name, heaps):
    if not any(heaps):
        return name == "misere"
    return any(not winning(name, after) for _, after in moves(name, heaps))

@lru_cache(maxsize=9)
def grundy(n):
    reachable = {grundy(n - take) for take in MOVES["subtraction"] if take <= n}
    return next(i for i in range(4) if i not in reachable)

def expected(name, args):
    require(safe(name, args), "unsafe game invocation")
    if not all(0 <= n <= 8 for n in args):
        return "none"
    if name == "grundy":
        return f"some {grundy(args[0])}"
    wins = [move for move, after in moves(name, tuple(args)) if not winning(name, after)]
    first = min(wins, default=(-1, -1))
    return f"some {len(wins)} {first[0]} {first[1]}"

def candidates(name):
    sizes = tuple(range(9)) + (I64_MIN, -1, 9, I64_MAX)
    if name == "grundy":
        return [(n,) for n in sizes]
    result = list(product(range(9), repeat=3))
    for bad in sizes[-4:]:
        result.extend([(bad, 0, 0), (0, bad, 0), (0, 0, bad)])
    return result

def harness(name, args, i):
    require(safe(name, args), "unsafe invocation")
    symbol = f"{PREFIX}{i}"
    invocation = ", ".join(map(str, args))
    fields = "v" if name == "grundy" else "v[0], v[1], v[2]"
    return (f"bind candidate_{i} = game_{name}({invocation});\n"
            f'match on candidate_{i} {{ case None {{ print("{symbol} none"); }} '
            f'case Some(v) {{ print("{symbol} some", {fields}); }} }}\n')

def load(root=FAMILY):
    return load_manifest(root, FORMAT, safe, expected, MUTANTS)

def verify(archive, root=FAMILY):
    return replay_family(archive, root, load, candidates, expected, MUTANTS, harness, PREFIX,
                         8, "impartial", "scarp-impartial-evidence/v1")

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
