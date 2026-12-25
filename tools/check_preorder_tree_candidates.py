"""Compare preorder tape workflows with an independent recursive tree oracle."""
import argparse
from dataclasses import dataclass
from itertools import combinations, product
import json
from pathlib import Path
import re

from scarp_research_evidence import replay_family
from scarp_research_release import COMMIT, I64_MAX, I64_MIN, i64, parse_json, read_small, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "preorder-tree-alpha1"
ARITY = {"stats":1, "extent":2, "mirror":1, "ancestor":3}
PREFIX = "scarp-preorder-"
LIMIT = 80
MUTANTS = {
    "stats": [
        ("counts_unary_nodes_as_leaves", "left_chain", "tape[index + 1] == 0 and tape[index + 2] == 0",
         "tape[index + 1] == 0 or tape[index + 2] == 0"),
        ("zero_based_height", "balanced", "var pending = [array: 1,0,0,0,0,0,0];",
         "var pending = [array: 0,0,0,0,0,0,0];"),
    ],
    "extent": [
        ("drops_last_null_token", "leaf_extent", "subtree_end(tape, start) - start",
         "subtree_end(tape, start) - start - 1"),
        ("always_chooses_root", "left_child_extent", "node_position(tape, ordinal)", "node_position(tape, 0)"),
    ],
    "mirror": [
        ("reverses_stack_push_order", "left_to_right_chain",
         "pending = array_set(pending, top, left);\n            pending = array_set(pending, top + 1, right);",
         "pending = array_set(pending, top, right);\n            pending = array_set(pending, top + 1, left);"),
        ("returns_old_tape", "balanced_swaps_labels", "Some(result)", "Some(tape)"),
    ],
    "ancestor": [
        ("contains_only_one_node", "shared_parent", "first < end and second < end", "first < end or second < end"),
        ("excludes_the_node_itself", "ordinal_not_label", "index <= first and index <= second",
         "index < first and index < second"),
    ],
}

@dataclass(frozen=True)
class Node:
    label: int
    start: int
    stop: int
    left: "Node | None"
    right: "Node | None"

class MalformedTree(ValueError):
    """The tape is not exactly one complete tree."""

def parse_tree(tape):
    def parse(index):
        if index == len(tape):
            raise MalformedTree("expected a child token")
        label = tape[index]
        if label == 0:
            return None, index + 1
        if not 1 <= label <= 3:
            raise MalformedTree("invalid non-null label")
        left, next_index = parse(index + 1)
        right, end = parse(next_index)
        return Node(label, index, end, left, right), end
    tree, stop = parse(0)
    if tree is None or stop != len(tape):
        raise MalformedTree("null root or surplus tokens")
    return tree

def preorder(tree):
    if tree is None:
        return ()
    return (tree, *preorder(tree.left), *preorder(tree.right))

def statistics(tree):
    if tree is None:
        return 0, 0, 0
    h1, leaves1, total1 = statistics(tree.left)
    h2, leaves2, total2 = statistics(tree.right)
    return max(h1, h2) + 1, (leaves1 + leaves2) or 1, total1 + total2 + tree.label

def mirror_buffer(tree):
    if tree is None:
        return (0,)
    return (tree.label, *mirror_buffer(tree.right), *mirror_buffer(tree.left))

def path_to(tree, target, prefix=()):
    if tree is None:
        return ()
    path = (*prefix, tree)
    if tree is target:
        return path
    return path_to(tree.left, target, path) or path_to(tree.right, target, path)

def ancestor_ordinal(tree, first, second):
    nodes = preorder(tree)
    path_left, path_right = path_to(tree, nodes[first]), path_to(tree, nodes[second])
    shared = [a for a, b in zip(path_left, path_right) if a is b]
    return next(index for index, node in enumerate(nodes) if node is shared[-1])

def argument_ok(name, args):
    return (name in ARITY and type(args) in (list, tuple) and len(args) == ARITY[name] and
            type(args[0]) in (list, tuple) and len(args[0]) == 7 and
            all(i64(value) for value in [*args[0], *args[1:]]))

def expected_plain(name, args):
    require(argument_ok(name, args), f"{name}: malformed signed arguments")
    tape, *ordinals = args
    if any(not 0 <= o < 3 for o in ordinals):
        return "none"
    try:
        tree = parse_tree(tape)
    except MalformedTree:
        return "none"
    if name == "stats":
        data = statistics(tree)
    elif name == "mirror":
        data = mirror_buffer(tree)
    elif name == "extent":
        selected = preorder(tree)[ordinals[0]]
        data = selected.start, selected.stop - selected.start
    else:
        data = (ancestor_ordinal(tree, *ordinals),)
    return "some " + " ".join(map(str, data))

def expected_alias(name, args):
    return expected_plain(name, args) + " input " + " ".join(map(str, args[0]))

def shape_inventory():
    valid, invalid = [], []
    for indices in combinations(range(7), 3):
        occupied = set(indices)
        mask = tuple(int(i in occupied) for i in range(7))
        try:
            parse_tree(mask)
        except MalformedTree:
            invalid.append(mask)
        else:
            valid.append(mask)
    return tuple(valid), tuple(invalid)

def labelled(mask, labels):
    allocator = iter(labels)
    return tuple(next(allocator) if flag else 0 for flag in mask)

def cases(name):
    valid, invalid_shapes = shape_inventory()
    invalid = [*invalid_shapes, (0,)*7, (1,)*7, (I64_MIN, 2, 0, 0, 3, 0, 0),
               (1, 2, 0, 0, I64_MAX, 0, 0), (1, 2, 0, 0, 4, 0, 0)]
    all_labels = tuple(product(range(1, 4), repeat=3))
    tapes = [labelled(shape, labels) for shape in valid for labels in all_labels]
    if name in ("stats", "mirror"):
        return [(tape,) for tape in [*tapes, *invalid]]
    if name == "extent":
        return [*product(tapes, range(3)), *((tape, 0) for tape in invalid),
                *((tapes[0], ordinal) for ordinal in (I64_MIN, -1, 3, I64_MAX))]
    small = [labelled(shape, labels) for shape in valid for labels in ((1, 2, 3), (2, 2, 2))]
    return [*product(small, range(3), range(3)), *((tape, 0, 1) for tape in invalid),
            *((tapes[0], value, 0) for value in (I64_MIN, -1, 3, I64_MAX)),
            *((tapes[0], 0, value) for value in (I64_MIN, -1, 3, I64_MAX))]

def harness(name, args, index):
    require(argument_ok(name, args), f"{name}: unsafe input tape shape")
    tape, *ordinals = args
    source = f"input_{index}"
    answer = f"answer_{index}"
    literal = ", ".join(map(str, tape))
    arguments = ", ".join([source, *map(str, ordinals)])
    underlying = ", ".join(f"{source}[{i}]" for i in range(7))
    if name == "ancestor":
        payload = "v"
    else:
        width = {"extent":2, "stats":3, "mirror":7}[name]
        payload = ", ".join(f"v[{i}]" for i in range(width))
    label = f"{PREFIX}{index}"
    return (f"bind {source} = [array: {literal}];\n"
            f"bind {answer} = tree_{name}({arguments});\n"
            f'match on {answer} {{ case None {{ print("{label} none", "input", {underlying}); }} '
            f'case Some(v) {{ print("{label} some", {payload}, "input", {underlying}); }} }}\n')

def records(root=FAMILY):
    raw = read_small(root / "manifest.json")
    manifest = parse_json(raw.decode())
    require(manifest["format"] == "scarp-research-preorder-tree/v1"
            and manifest["intended_use"] == "curated_training_candidate", "candidate schema")
    require(manifest["validation"] == {"status":"pending"} and manifest["license_status"] == "pending_review",
            "review gate")
    require(manifest["compiler"] == COMMIT, "compiler source pin")
    refs = manifest["syntax_references"]
    require(len(set(refs)) == len(refs) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", ref
    ) and ".." not in ref.split("/") for ref in refs), "unversioned syntax citation")
    tasks = manifest["tasks"]
    require(set(tasks) == set(ARITY), "task inventory")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(raw), "common.srp":sha256(common)}
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"contract", "invariant", "cases"} and all(
            type(task[key]) is str and task[key].strip() for key in ("contract", "invariant")
        ), f"{name}: contract fields")
        file = f"{name}.srp"
        payload = read_small(root / file)
        hashes[file] = sha256(payload)
        sources[name] = common.decode() + "\n" + payload.decode()
        labels, args_seen = set(), set()
        require(6 <= len(task["cases"]) <= 12, f"{name}: explicit case count")
        for label, args, observation in task["cases"]:
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in labels, f"{name}: invalid case label")
            labels.add(label)
            require(argument_ok(name, args), f"{name}: malformed input arguments")
            key = (tuple(args[0]), *args[1:])
            require(key not in args_seen, f"{name}: repeated input args")
            args_seen.add(key)
            require(observation == expected_plain(name, args), f"{name}/{label}: fixture drift")
    return tasks, sources, hashes

def verify(archive, root=FAMILY):
    return replay_family(archive, root, records, cases, expected_alias, MUTANTS,
                         harness, PREFIX, LIMIT, "preorder", "scarp-preorder-tree-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    proof = verify(args.archive)
    content = json.dumps(proof, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, result in proof["tasks"].items():
        print(f"{name}: {result['explicit']['cases']} explicit, {result['generated']['cases']} generated, "
              f"{len(result['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
