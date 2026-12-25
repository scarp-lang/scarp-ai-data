#!/usr/bin/env python3
"""Check the candidate schema and replay shortest-jump cases with pinned Scarp."""

import argparse
from collections import deque
from hashlib import sha256
from io import BytesIO
from itertools import islice, product
import json
from pathlib import Path
import random
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from check_individual_lookup import integer, no_duplicates
from individual_quality import validate_learning

VERSION = "0.0.8-alpha.2"
COMMIT = "65dd873ef80347ca31b29b2e0e7b3d798337a568"
TARGET = "x86_64-unknown-linux-gnu"
STEM = f"scarp-{VERSION}-{TARGET}"
URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{STEM}.tar.gz"
DIGEST = "0eb7f04b2589792e0cf10490b0d01f2286599f6e0099d647b5fc0b4943c23d71"
COMPILER = dict(version=VERSION, commit=COMMIT, archive_url=URL, archive_sha256=DIGEST)
TASK = "shortest-forward-jumps"
RECORD = Path(__file__).resolve().parents[1] / "datasets" / "individual" / VERSION / f"{TASK}.json"
SIGNATURE = (
    "pure funcra shortest_forward_jumps(xs: list<integer>) "
    "-> result<tuple<integer, integer, integer>, string>"
)
MAX_I64, MIN_I64 = (1 << 63) - 1, -(1 << 63)
# These are semantic errors, not malformed programs. Both verification and
# execution must succeed before a changed output can kill a mutant.
MUTANTS = {
    "cap_63": ("if size > 64", "if size > 63"),
    "cap_65": ("if size > 64", "if size > 65"),
    "reject_zero": ("if xs[index] < 0", "if xs[index] <= 0"),
    "skip_goal_validation": ("if xs[index] < 0 {", "if xs[index] < 0 and index != size - 1 {"),
    "zero_length_path_missing": ("ways = list_push(ways, 1)", "ways = list_push(ways, 0)"),
    "latest_first_landing": ("count = count + ways[next];", "count = count + ways[next];\n                    first = next;"),
    "discard_equal_routes": ("count = count + ways[next];", "count = ways[next];"),
    "miss_farthest_landing": ("if ways[next] > 0 {", "if ways[next] > 0 and step + 1 < reach {"),
}


def oracle(xs):
    """Explicit graph and forward BFS, independent of reverse Scarp recurrence."""
    if len(xs) > 64:
        return "error length\n"
    if any(value < 0 for value in xs):
        return "error negative\n"
    if not xs:
        return "ok -1 0 -1\n"

    edges = [[j for j in range(i + 1, len(xs)) if j - i <= capacity]
             for i, capacity in enumerate(xs)]
    discovered = {0: (0, 1, -1)}
    queue = deque([0])
    while queue:
        i = queue.popleft()
        distance, paths, first = discovered[i]
        for j in edges[i]:
            landing = j if i == 0 else first
            if j not in discovered:
                discovered[j] = distance + 1, paths, landing
                queue.append(j)
            elif discovered[j][0] == distance + 1:
                _, existing, prior_landing = discovered[j]
                discovered[j] = distance + 1, existing + paths, min(landing, prior_landing)

    distance, paths, landing = discovered.get(len(xs) - 1, (-1, 0, -1))
    return f"ok {distance} {paths} {landing}\n"


def curated():
    # 31 two-node layers: an optimal route chooses one node at each layer.
    layered = (2, *(min(63, 2 * ((index + 1) // 2 + 1)) - index
                    for index in range(1, 63)), 0)
    return {
        "empty": (),
        "already_at_goal": (0,),
        "already_at_goal_huge_capacity": (MAX_I64,),
        "singleton_negative": (MIN_I64,),
        "adjacent_reachable": (1, 0),
        "start_stuck": (0, 5),
        "two_unique_hops": (1, 1, 0),
        "dead_end_after_initial_progress": (1, 0, 4, 0),
        "two_shortest_landings": (2, 2, 1, 0),
        "same_first_two_suffixes": (1, 2, 2, 1, 0),
        "many_longer_paths_not_counted": (4, 3, 2, 1, 0),
        "earliest_reachable_not_shortest": (2, 1, 2, 0, 0),
        "earliest_admissible_is_blocked": (2, 0, 1, 0),
        "tied_routes_after_reconvergence": (2, 2, 1, 2, 2, 1, 0),
        "unreachable_after_reconvergence": (2, 2, 1, 0, 5, 0),
        "clamp_start_before_arithmetic": (MAX_I64, 0),
        "clamp_late_before_arithmetic": (1, MAX_I64, 0, 0),
        "negative_goal_even_if_reachable": (MAX_I64, -1),
        "negative_unreachable_still_rejected": (0, 0, -1, 0),
        "negative_after_a_valid_shortcut": (MAX_I64, MIN_I64, 0, 0),
        "limit_max_distance": (1,) * 63 + (0,),
        "limit_many_paths": layered,
        "excess_length_precedes_negative": (MIN_I64,) + (0,) * 64,
        "excess_length_all_valid": (1,) * 65,
    }


def harness(xs, suffix=""):
    literal = "[list: " + (", ".join(map(str, xs)) or "<integer>") + "]"
    src, result = f"route_input{suffix}", f"route_result{suffix}"
    return (
        f"bind {src} = {literal};\n"
        f"bind {result} = shortest_forward_jumps({src});\n"
        f"assert({src} == {literal});\n"
        f'match on {result} {{ case Err(e) {{ print("error", e); }} '
        'case Ok(v) { print("ok", v[0], v[1], v[2]); } }\n'
    )


def load_cases():
    data = json.loads(RECORD.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    validate_learning(data)
    expected_fields = {
        "format": "scarp-individual-task/v1", "id": f"scarp-task-{TASK}",
        "compiler": COMPILER, "signature": SIGNATURE,
        "intended_use": "curated_training_candidate", "license_status": "pending_review",
        "validation": {"status": "pending"},
    }
    for key, value in expected_fields.items():
        if data[key] != value:
            raise ValueError(f"unexpected {key}")
    if not data["reference"].startswith(SIGNATURE + " {\n"):
        raise ValueError("reference/signature mismatch")
    provenance = data["provenance"]
    if (provenance["kind"] != "original_generated"
            or provenance["oracle"] != f"tools/{Path(__file__).name}:oracle"
            or not provenance["syntax_references"]
            or any(COMMIT not in link for link in provenance["syntax_references"])):
        raise ValueError("missing original provenance or pinned syntax references")
    wanted = curated()
    rows = {}
    for case in data["cases"]:
        label = case["id"]
        if label in rows or label not in wanted or set(case["arguments"]) != {"xs"}:
            raise ValueError(f"unexpected or repeated case {label}")
        xs = tuple(map(integer, case["arguments"]["xs"]))
        result = case["expected"]
        if (xs != wanted[label] or case["harness"] != harness(xs)
                or type(result["exit_code"]) is not int
                or result != dict(exit_code=0, stdout=oracle(xs), stderr="")):
            raise ValueError(f"fixture/oracle drift in {label}")
        rows[label] = xs
    if set(rows) != set(wanted) or len(set(rows.values())) != len(rows):
        raise ValueError("curated coverage is incomplete or repeated")
    return data["reference"], rows


def systematic(exclude):
    sampled = random.Random(0x53435205)
    families = [
        (xs for n in range(7) for xs in product(range(4), repeat=n)),
        (xs for n in range(1, 6) for xs in product((MIN_I64, 0, MAX_I64), repeat=n)),
        (tuple(sampled.choice((0, 1, 2, 4, 15, MAX_I64)) for _ in range(n))
         for n in (7, 8, 12, 24, 32, 63, 64, 65, 66) for _ in range(8)),
    ]
    seen = set(exclude)
    for values in families:
        for xs in values:
            if xs not in seen:
                seen.add(xs)
                yield xs


def compiler_from(archive, temporary):
    limit = 8 * 1024 * 1024
    with archive.open("rb") as stream:
        packed = stream.read(limit + 1)
    if len(packed) > limit or sha256(packed).hexdigest() != DIGEST:
        raise ValueError("official archive digest mismatch")
    with tarfile.open(fileobj=BytesIO(packed), mode="r:gz") as package:
        def member(name, cap):
            requested = f"{STEM}/{name}"
            entries = [item for item in package if item.name == requested]
            if len(entries) != 1 or not entries[0].isfile() or not 0 < entries[0].size <= cap:
                raise ValueError(f"invalid packaged {name}")
            return package.extractfile(entries[0]).read()

        info = dict(line.split("=", 1) for line in member("BUILD-INFO.txt", 4096).decode().splitlines())
        for key, value in dict(version=VERSION, target=TARGET, commit=COMMIT, working_tree="clean").items():
            if info.get(key) != value:
                raise ValueError(f"unexpected compiler build field {key}")
        binary_bytes = member("scarp", limit)
    executable = temporary / "scarp"
    executable.write_bytes(binary_bytes)
    executable.chmod(0o700)
    check = subprocess.run([executable, "--version"], capture_output=True, timeout=10, check=True)
    if check.stderr or check.stdout != f"scarp {VERSION}\n".encode():
        raise ValueError("compiler version output mismatch")
    return executable, sha256(binary_bytes).hexdigest()


def groups(samples):
    """Bound VM work without dropping long witnesses."""
    short = []
    for xs in samples:
        if len(xs) >= 24:
            if short:
                yield short
                short = []
            yield [xs]
        else:
            short.append(xs)
            if len(short) == 16:
                yield short
                short = []
    if short:
        yield short


def replay(exe, source, reference, cases):
    source.write_text(reference + "\n" + "".join(harness(xs, str(n)) for n, xs in enumerate(cases)),
                      encoding="utf-8")
    for command in ("verify", "exec"):
        child = subprocess.run([exe, command, source], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=12)
        if child.returncode or child.stderr or (command == "verify" and child.stdout):
            raise RuntimeError(f"{command} status {child.returncode}: {child.stdout!r} {child.stderr!r}")
    return child.stdout.decode("utf-8").splitlines(keepends=True)


def mutate(reference, name):
    old, new = MUTANTS[name]
    if reference.count(old) != 1:
        raise ValueError(f"mutation anchor drift: {name}")
    return reference.replace(old, new)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, help="official Linux x86_64 archive; omitted for schema-only")
    cli.add_argument("--systematic", action="store_true", help="include deterministic bounded differential cases")
    args = cli.parse_args()
    if args.systematic and args.archive is None:
        cli.error("--systematic requires --archive")
    reference, rows = load_cases()
    if args.archive is None:
        print(f"{len(rows)} curated fixtures checked structurally; no compiler was run")
        return

    additional = list(systematic(rows.values())) if args.systematic else []
    with TemporaryDirectory() as folder:
        temp = Path(folder)
        executable, binary_hash = compiler_from(args.archive, temp)
        fixture = temp / "shortest-jumps.srp"
        print(f"Scarp {VERSION} archive SHA-256 {DIGEST}; executable SHA-256 {binary_hash}")
        calls = 0
        for group in groups([*rows.values(), *additional]):
            calls += 2
            actual = replay(executable, fixture, reference, group)
            expected = list(map(oracle, group))
            if actual != expected:
                raise AssertionError(f"input {group!r}: got {actual!r}, expected {expected!r}")
        print(f"{len(rows)} curated + {len(additional)} distinct systematic cases; {calls} verify/exec CLI calls")

        for name in MUTANTS:
            counterexamples = []
            altered = mutate(reference, name)
            names = iter(rows)
            for group in groups(rows.values()):
                labels = list(islice(names, len(group)))
                actual = replay(executable, fixture, altered, group)
                if len(actual) != len(group):
                    raise AssertionError(f"{name}: wrong output row count")
                for label, xs, got in zip(labels, group, actual):
                    wanted = oracle(xs)
                    if got != wanted:
                        counterexamples.append((label, got.strip(), wanted.strip()))
            if not counterexamples:
                raise AssertionError(f"undetected semantic mutant: {name}")
            label, actual, expected = counterexamples[0]
            print(f"{name}: {len(counterexamples)} differences; first {label}: {actual!r} != {expected!r}")
        print(f"{len(MUTANTS)} compiling semantic mutants rejected")


if __name__ == "__main__":
    main()
