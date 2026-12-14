"""Validate and hash standalone research manifests without interpreting Scarp."""
import re

from scarp_research_release import COMMIT, parse_json, read_small, require, sha256

MANIFEST_KEYS = {"format", "intended_use", "validation", "license_status",
                 "compiler", "syntax_references", "tasks"}
TASK_KEYS = {"contract", "invariant", "cases"}
REVISION_PREFIX = f"https://github.com/scarp-lang/scarp/blob/{COMMIT}/"
CASE_ID = re.compile("[a-z][a-z0-9_]*")
SOURCE_PATH = re.compile("[a-zA-Z0-9_./-]+")


def valid_reference(ref):
    if type(ref) is not str or not ref.startswith(REVISION_PREFIX):
        return False
    path = ref[len(REVISION_PREFIX):]
    return SOURCE_PATH.fullmatch(path) and not set(path.split("/")) & {"", ".", ".."}


def canonical_arguments(value):
    if type(value) is list:
        return tuple(canonical_arguments(item) for item in value)
    return value


def load_manifest(root, schema, accepts, expected, mutations):
    """Read candidates and enforce a unique, behavior-backed explicit inventory."""
    raw = read_small(root / "manifest.json")
    manifest = parse_json(raw.decode())
    require(type(manifest) is dict and set(manifest) == MANIFEST_KEYS, "manifest field mismatch")
    require(manifest["format"] == schema and manifest["intended_use"] == "curated_training_candidate",
            "candidate format")
    require(manifest["validation"] == {"status":"pending"} and manifest["license_status"] == "pending_review",
            "candidate review gate changed")
    require(manifest["compiler"] == COMMIT, "compiler source mismatch")
    refs = manifest["syntax_references"]
    require(type(refs) is list and all(valid_reference(ref) for ref in refs)
            and len(set(refs)) == len(refs) >= 3, "unstable syntax references")
    tasks = manifest["tasks"]
    require(type(tasks) is dict and set(tasks) == set(mutations), "unexpected task inventory")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(raw), "common.srp":sha256(common)}
    sources = {}
    for name, task in tasks.items():
        require(type(task) is dict and set(task) == TASK_KEYS and all(
            type(task[key]) is str and task[key].strip() for key in ("contract", "invariant")
        ), f"{name}: metadata")
        entry = f"{name}.srp"
        code = read_small(root / entry)
        hashes[entry] = sha256(code)
        sources[name] = common.decode() + "\n" + code.decode()
        labels, seen = set(), set()
        cases = task["cases"]
        require(type(cases) is list and 6 <= len(cases) <= 16, f"{name}: explicit case count")
        for case in cases:
            require(type(case) is list and len(case) == 3, f"{name}: invalid case row")
            label, args, want = case
            require(type(label) is str and CASE_ID.fullmatch(label) and label not in labels,
                    f"{name}: bad case label")
            require(type(args) is list and accepts(name, args) and canonical_arguments(args) not in seen,
                    f"{name}/{label}: repeated or unsafe input")
            labels.add(label)
            seen.add(canonical_arguments(args))
            require(want == expected(name, args), f"{name}/{label}: fixture drift")
        require(all(case_id in labels for _, case_id, _, _ in mutations[name]), f"{name}: mutant witness missing")
    return tasks, sources, hashes
