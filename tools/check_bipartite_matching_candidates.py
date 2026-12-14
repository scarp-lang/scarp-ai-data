"""Verify exact diagnostics and results of small bipartite matching workflows."""
import argparse
from functools import lru_cache
from itertools import combinations, product
import json
from pathlib import Path
import re

from scarp_research_evidence import replay_family
from scarp_research_release import COMMIT, I64_MAX, I64_MIN, i64, parse_json, read_small, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "bipartite-matching-alpha1"
NAMES = {"size", "canonical", "perfect", "hall"}
SIDES = range(3)
UNMATCHED = 3
PREFIX = "scarp-matching-"
LIMIT = 32
MUTANTS = {
    "size": [
        ("never_skips_left_vertex", "first_row_empty", "var score = best[tail + used];", "var score = 0;"),
        ("allows_right_reuse", "all_share_one_right",
         "right_available(used, right) and has_edge(graph, left, right)", "has_edge(graph, left, right)"),
    ],
    "canonical": [
        ("picks_first_feasible_without_preserving_optimum", "greedy_trap",
         "best[8 * (left + 1) + extended] + 1 == score", "score >= 0"),
        ("unmatched_collides_with_right_zero", "no_edges", "[array: 3,3,3]", "[array: 0,0,0]"),
    ],
    "perfect": [
        ("overwrites_instead_of_counting", "complete", "ways += count[", "ways = count["),
        ("never_seeds_full_matching", "complete", "0,0,0,0,0,0,0,1", "0,0,0,0,0,0,0,0"),
    ],
    "hall": [
        ("ties_prefer_largest_mask", "tie_between_positive_witnesses",
         "if deficit > maximum_deficit", "if deficit >= maximum_deficit"),
        ("adds_neighbor_bits_with_multiplicity", "all_share_one_right",
         "adjacent |= 1 << right;", "adjacent += 1 << right;"),
    ],
}

def valid_argument(args):
    return type(args) in (list, tuple) and len(args) == 1 and i64(args[0])

@lru_cache(maxsize=512)
def neighbors(graph):
    # Read the fixed-width descriptor as a Boolean matrix, not as subset
    # states from the Scarp's matching table. Each slice is one left row.
    bits = format(graph, "09b")[::-1]
    return tuple(frozenset(right for right, present in enumerate(bits[3 * left:3 * left + 3])
                           if present == "1") for left in SIDES)

@lru_cache(maxsize=512)
def all_assignments(graph):
    edges = neighbors(graph)
    order = (*SIDES, UNMATCHED)
    feasible = []
    for assignment in product(order, repeat=3):
        used = [right for right in assignment if right != UNMATCHED]
        if len(used) != len(set(used)):
            continue
        if any(right != UNMATCHED and right not in edges[left] for left, right in enumerate(assignment)):
            continue
        feasible.append((len(used), assignment))
    return tuple(feasible)

def hall_witness(graph):
    adjacency = neighbors(graph)
    choices = []
    for count in range(1, 4):
        for rows in combinations(SIDES, count):
            replies = set().union(*(adjacency[left] for left in rows))
            deficiency = len(rows) - len(replies)
            if deficiency > 0:
                choices.append((-deficiency, sum(2**left for left in rows),
                                sum(2**right for right in replies)))
    if not choices:
        return None
    negative, left, right = min(choices)
    return left, right, -negative

def expected(name, args):
    require(name in NAMES and valid_argument(args), f"{name}: malformed signed graph input")
    graph, = args
    if not 0 <= graph < 512:
        return "error invalid" if name == "hall" else "none"
    if name == "hall":
        candidate = hall_witness(graph)
        return "adequate" if candidate is None else "witness " + " ".join(map(str, candidate))
    feasible = all_assignments(graph)
    if name == "perfect":
        return f"some {sum(count == 3 for count, _ in feasible)}"
    best, winning_tuple = min((-count, assignment) for count, assignment in feasible)
    if name == "size":
        return f"some {-best}"
    return "some " + " ".join(map(str, winning_tuple))

def candidates(name):
    require(name in NAMES, "unknown matching candidate")
    return [(mask,) for mask in [*range(512), I64_MIN, -1, 512, I64_MAX]]

def harness(name, args, index):
    require(name in NAMES and valid_argument(args), f"{name}: unsafe argument")
    local = f"answer_{index}"
    label = f"{PREFIX}{index}"
    bind = f"bind {local} = matching_{name}({args[0]});\n"
    if name == "hall":
        return (bind + f'match on {local} {{ case Err(e) {{ print("{label} error", e); }} '
                f'case Ok(o) {{ match on o {{ case None {{ print("{label} adequate"); }} '
                f'case Some(v) {{ print("{label} witness", v[0], v[1], v[2]); }} }} }} }}\n')
    payload = "v[0], v[1], v[2]" if name == "canonical" else "v"
    return (bind + f'match on {local} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {payload}); }} }}\n')

def records(root=FAMILY):
    raw = read_small(root / "manifest.json")
    manifest = parse_json(raw.decode())
    require(manifest["format"] == "scarp-research-bipartite-matching/v1"
            and manifest["intended_use"] == "curated_training_candidate", "candidate format")
    require(manifest["validation"] == {"status":"pending"} and manifest["license_status"] == "pending_review",
            "candidate review gate changed")
    require(manifest["compiler"] == COMMIT, "compiler source mismatch")
    refs = manifest["syntax_references"]
    require(len(set(refs)) == len(refs) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", ref
    ) and ".." not in ref.split("/") for ref in refs), "unstable syntax references")
    tasks = manifest["tasks"]
    require(set(tasks) == NAMES, "unexpected task inventory")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(raw), "common.srp":sha256(common)}
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"contract", "invariant", "cases"} and all(
            type(task[key]) is str and task[key].strip() for key in ("contract", "invariant")
        ), f"{name}: metadata")
        entry = f"{name}.srp"
        code = read_small(root / entry)
        hashes[entry] = sha256(code)
        sources[name] = common.decode() + "\n" + code.decode()
        labels, seen = set(), set()
        require(6 <= len(task["cases"]) <= 12, f"{name}: explicit case count")
        for label, args, want in task["cases"]:
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in labels, f"{name}: bad case label")
            labels.add(label)
            require(valid_argument(args) and args[0] not in seen, f"{name}: repeated/malformed graph")
            seen.add(args[0])
            require(want == expected(name, args), f"{name}/{label}: fixture drift")
    return tasks, sources, hashes

def verify(archive, root=FAMILY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS,
                         harness, PREFIX, LIMIT, "matching", "scarp-bipartite-native-evidence/v1")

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
