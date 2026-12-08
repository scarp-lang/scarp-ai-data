"""Verify monotone-grid dynamic programming candidates on published Scarp."""
import argparse
from functools import lru_cache
from itertools import combinations, product
import json
from pathlib import Path
import re

from scarp_research_evidence import replay_family
from scarp_research_release import COMMIT, I64_MAX, I64_MIN, i64, parse_json, read_small, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "grid-dp-alpha1"
ARITY = {"count":1, "visit":2, "kth":2, "best":2}
MUTANTS = {
    "count": [
        ("counts_empty_prefix_twice", "all_open", "if index == 0 { ways = 1; }",
         "if index == 0 { ways = 2; }"),
        ("treats_start_as_unconditionally_open", "start_blocked",
         "return (mask & (1 << index)) == 0;", "return index == 0 or (mask & (1 << index)) == 0;"),
    ],
    "visit": [
        ("adds_instead_of_multiplies", "central_waypoint", "prefixes[index] * suffixes[index]",
         "prefixes[index] + suffixes[index]"),
        ("counts_only_the_suffix", "central_waypoint", "prefixes[index] * suffixes[index]", "suffixes[index]"),
    ],
    "kth": [
        ("reverses_rank_order", "first_route", "var remaining = ordinal;",
         "var remaining = counts[0] - ordinal - 1;"),
        ("rejects_last_ordinal", "last_route", "ordinal >= counts[0]", "ordinal >= counts[0] - 1"),
    ],
    "best": [
        ("prefers_right_on_ties", "all_ties", "totals[index + 4] <= totals[index + 1]",
         "totals[index + 4] < totals[index + 1]"),
        ("drops_destination_charge", "cost_includes_finish", "array_set(totals, 11, costs[11])",
         "array_set(totals, 11, 0)"),
    ],
}

def arguments_ok(name, args):
    if name not in ARITY or type(args) not in (list, tuple) or len(args) != ARITY[name] or not i64(args[0]):
        return False
    if name == "count":
        return True
    if name == "best":
        return type(args[1]) in (list, tuple) and len(args[1]) == 12 and all(i64(x) for x in args[1])
    return i64(args[1])

def path_inventory():
    # Choose exactly two of the five positions for downward moves,
    # independently of obstacles, weights or any dynamic programming.
    for down_at in combinations(range(5), 2):
        code = 0
        cells = [0]
        for step in range(5):
            right = step not in down_at
            code = code * 2 + right
            cells.append(cells[-1] + (1 if right else 4))
        yield code, tuple(cells)

UNFILTERED = tuple(sorted(path_inventory()))

@lru_cache(maxsize=4096)
def allowed_paths(mask):
    blocked = {i for i in range(12) if mask & (1 << i)}
    return tuple((code, cells) for code, cells in UNFILTERED if blocked.isdisjoint(cells))

def answer(name, args):
    require(arguments_ok(name, args), f"{name}: malformed signed arguments")
    mask = args[0]
    if not 0 <= mask < 4096:
        return "none"
    paths = allowed_paths(mask)
    if name == "count":
        return f"some {len(paths)}"
    if name == "visit":
        at = args[1]
        if not 0 <= at < 12:
            return "none"
        return f"some {sum(at in cells for _, cells in paths)}"
    if name == "kth":
        rank = args[1]
        return f"some {paths[rank][0]}" if 0 <= rank < len(paths) else "none"
    costs = args[1]
    if not paths or any(not -1_000_000 <= c <= 1_000_000 for c in costs):
        return "none"
    total, code = min((sum(costs[i] for i in cells), code) for code, cells in paths)
    return f"some {total} {code}"

def candidates(name):
    bad_masks = (I64_MIN, -1, 4096, I64_MAX)
    if name == "count":
        return [(mask,) for mask in [*range(4096), *bad_masks]]
    # All single and paired obstacles exercise both incoming directions;
    # cutsets and a mixed mask add topology not present in small sets.
    masks = sorted({0, 18, 4095, 0x844, 0x192, 0x5AA}
                   | {1 << cell for cell in range(12)}
                   | {(1 << x) | (1 << y) for x, y in combinations(range(12), 2)})
    if name == "visit":
        return [*product(masks, range(12)), *((mask, 0) for mask in bad_masks),
                *((0, cell) for cell in (I64_MIN, -1, 12, I64_MAX))]
    if name == "kth":
        return [(mask, rank) for mask in masks for rank in range(len(allowed_paths(mask)) + 1)] + [
            *((mask, 0) for mask in bad_masks), *((0, ordinal) for ordinal in (I64_MIN, -1, I64_MAX))
        ]
    zeroes = (0,) * 12
    signed_profiles = [zeroes, (1_000_000,) * 12, (-1_000_000,) * 12,
                       tuple(4 if i % 2 else -4 for i in range(12)),
                       tuple(i * i if i % 3 else -3 * i for i in range(12))]
    signed_profiles.extend(tuple(7 if i == bonus else -1 for i in range(12)) for bonus in range(12))
    invalid = [(0, (bad, *zeroes[1:])) for bad in (I64_MIN, -1_000_001, 1_000_001, I64_MAX)]
    return [*product(masks, signed_profiles), *invalid, *((mask, zeroes) for mask in bad_masks)]

def harness(name, args, index):
    require(arguments_ok(name, args), f"{name}: unsafe interpolation")
    literals = [str(args[0])]
    if name == "best":
        literals.append("[array: " + ", ".join(map(str, args[1])) + "]")
    elif name != "count":
        literals.append(str(args[1]))
    binding = f"answer_{index}"
    label = f"scarp-grid-dp-{index}"
    fields = "v[0], v[1]" if name == "best" else "v"
    return (f"bind {binding} = grid_{name}({', '.join(literals)});\n"
            f'match on {binding} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def records(root=FAMILY):
    raw = read_small(root / "manifest.json")
    manifest = parse_json(raw.decode())
    require(manifest["format"] == "scarp-research-grid-dp/v1"
            and manifest["intended_use"] == "curated_training_candidate", "task format")
    require(manifest["validation"] == {"status":"pending"} and manifest["license_status"] == "pending_review",
            "candidate review state changed")
    require(manifest["compiler"] == COMMIT, "pinned compiler does not match")
    refs = manifest["syntax_references"]
    require(len(set(refs)) == len(refs) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", ref
    ) and ".." not in ref.split("/") for ref in refs), "mutable or malformed source references")
    tasks = manifest["tasks"]
    require(set(tasks) == set(ARITY), "unexpected task names")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(raw), "common.srp":sha256(common)}
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"contract", "invariant", "cases"} and all(
            type(task[k]) is str and task[k].strip() for k in ("contract", "invariant")
        ), f"{name}: malformed contract fields")
        program = f"{name}.srp"
        source = read_small(root / program)
        hashes[program] = sha256(source)
        sources[name] = common.decode() + "\n" + source.decode()
        cases = task["cases"]
        require(6 <= len(cases) <= 12, f"{name}: explicit fixture count")
        labels, seen = set(), set()
        for label, args, expected in cases:
            require(re.fullmatch("[a-z][a-z0-9_]*", label) and label not in labels,
                    f"{name}: repeated or malformed label")
            labels.add(label)
            require(arguments_ok(name, args), f"{name}: malformed case arguments")
            key = tuple(tuple(arg) if isinstance(arg, list) else arg for arg in args)
            require(key not in seen, f"{name}: repeated arguments")
            seen.add(key)
            require(expected == answer(name, args), f"{name}/{label}: expected fixture drift")
    return tasks, sources, hashes

def verify(archive, root=FAMILY):
    return replay_family(archive, root, records, candidates, answer, MUTANTS,
                         harness, "scarp-grid-dp-", 80, "grid-dp",
                         "scarp-grid-dp-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args()
    evidence = verify(options.archive)
    content = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    with options.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, report in evidence["tasks"].items():
        print(f"{name}: {report['explicit']['cases']} explicit, {report['generated']['cases']} generated, "
              f"{len(report['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
