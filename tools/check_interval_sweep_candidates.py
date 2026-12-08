"""Verify four half-open interval candidates against independent finite oracles."""
import argparse
from itertools import combinations, product
import json
from pathlib import Path
from random import Random

from scarp_research_evidence import replay_family
from scarp_research_manifest import load_manifest
from scarp_research_release import I64_MAX, I64_MIN, i64, require, sha256

DIRECTORY = Path(__file__).resolve().parents[1] / "research" / "interval-sweep-alpha1"
FORMAT = "scarp-research-interval-sweep/v1"
PREFIX = "scarp-interval-sweep-"
LIMIT = 32
SLOTS = 4
MAX_PACKED = 8**SLOTS - 1
ARITY = {"peak": 10, "overload": 11, "coverage": 9, "pairs": 9}
MUTANTS = {
    "peak": [
        ("prefers_the_last_tied_peak", "earliest_tie",
         "if load > maximum {", "if load >= maximum {"),
        ("only_first_weight_is_unpacked", "weighted_nested",
         "load += sweep_delta(codes[position], packed);",
         "load += sweep_delta(codes[position], packed & 7);"),
    ],
    "overload": [
        ("equal_capacity_is_rejected", "exact_capacity",
         "if load > capacity", "if load >= capacity"),
        ("reports_limit_instead_of_actual_load", "simultaneous_overload",
         "return new option<tuple<integer, integer>>::Some((current, load));", "return new option<tuple<integer, integer>>::Some((current, capacity));"),
    ],
    "coverage": [
        ("counts_idle_gaps_as_covered", "idle_gap",
         "if active > 0 {", "if active >= 0 {"),
        ("confuses_union_and_repeated_coverage", "single_interval",
         "if active > 1 {", "if active >= 1 {"),
    ],
    "pairs": [
        ("starts_before_ends_at_shared_boundary", "touch_only",
         "return first % 2 < second % 2;", "return first % 2 > second % 2;"),
        ("takes_first_discovered_pair", "lexicographic_not_chronological",
         "first_left < 0 or left < first_left or (left == first_left and right < first_right)",
         "first_left < 0"),
    ],
}


def safe_arguments(name, args):
    return (name in ARITY and type(args) in (list, tuple)
            and len(args) == ARITY[name] and all(i64(value) for value in args))


def interval_inputs(args):
    count = args[0]
    if count not in range(SLOTS + 1):
        return None
    intervals = tuple(zip(args[1 : 1 + count], args[5 : 5 + count]))
    if any(start > end for start, end in intervals):
        return None
    return intervals


def intersection_length(intervals):
    start = max(start for start, _ in intervals)
    end = min(end for _, end in intervals)
    return max(0, end - start)


def inclusion_exclusion_coverage(intervals):
    """Compute areas directly from subset intersections, not cursor events."""
    union = repeated = 0
    for size in range(1, len(intervals) + 1):
        total = sum(intersection_length(subset) for subset in combinations(intervals, size))
        union += (-1) ** (size - 1) * total
        if size > 1:
            repeated += (-1) ** size * (size - 1) * total
    return union, repeated


def load_at(intervals, weights, point):
    """Evaluate the load by membership rather than sorted event deltas."""
    return sum(weight for (start, end), weight in zip(intervals, weights) if start <= point < end)


def oracle(name, args):
    require(safe_arguments(name, args), "malformed signed interval arguments")
    intervals = interval_inputs(args)
    if intervals is None:
        return None
    if name == "coverage":
        union, repeated = inclusion_exclusion_coverage(intervals)
        return (union, repeated) if union <= I64_MAX else None
    if name == "pairs":
        pairs = [pair for pair in combinations(range(len(intervals)), 2)
                 if intersection_length(tuple(intervals[index] for index in pair)) > 0]
        return (len(pairs), *pairs[0]) if pairs else (0, -1, -1)
    packed = args[9]
    if not 0 <= packed <= MAX_PACKED:
        return None
    weights = tuple(int(digit) for digit in format(packed, "04o")[::-1])
    if name == "overload" and args[10] < 0:
        return None
    # A positive load can increase only at an interval start. Sampling all
    # starts also sees simultaneous ends by direct half-open membership.
    points = sorted({start for start, _ in intervals})
    loads = [(point, load_at(intervals, weights, point)) for point in points]
    if name == "overload":
        return next(((point, load) for point, load in loads if load > args[10]), (0, 0))
    positive = [(-load, point) for point, load in loads if load > 0]
    if not positive:
        return 0, 0
    negative, first = min(positive)
    return -negative, first


def expected(name, args):
    result = oracle(name, args)
    if result is None:
        return "none"
    return "some " + " ".join(map(str, result))


def flatten(intervals, padding=()):
    require(len(intervals) <= SLOTS and len(intervals) + len(padding) <= SLOTS,
            "too many interval descriptors")
    tape = tuple(intervals) + tuple(padding) + ((0, 0),) * (SLOTS - len(intervals) - len(padding))
    return (len(intervals), *(a for a, _ in tape), *(b for _, b in tape))


def weights_value(weights):
    return sum(weight * 8**slot for slot, weight in enumerate(weights))


def schedules():
    choices = tuple(combinations((-2, 0, 1, 3), 2)) + ((0, 0),)
    for size in range(4):
        yield from product(choices, repeat=size)
    # Exhaust every four-slot arrangement over these intervals with
    # adjacent, nested, coincident, disjoint and empty representatives.
    yield from product(((-2, 0), (0, 1), (1, 3), (-2, 3), (0, 0)), repeat=4)
    seed = Random(0x47960B2)
    wide = (I64_MIN, I64_MIN + 1, -100, -1, 0, 1, 100, I64_MAX - 1, I64_MAX)
    for _ in range(110):
        yield tuple(tuple(sorted(seed.sample(wide, 2))) for _ in range(seed.randrange(1, 5)))
    for bad in ((1, 0), (I64_MAX, I64_MIN)):
        for where in range(SLOTS):
            yield ((0, 1),) * where + (bad,) + ((-1, 0),) * (SLOTS - where - 1)


def candidates(name):
    require(name in ARITY, "unknown interval candidate")
    rows = []
    for index, schedule in enumerate(schedules()):
        base = flatten(schedule)
        if name in ("coverage", "pairs"):
            rows.append(base)
            continue
        variants = {MAX_PACKED, weights_value((index + 2 * i) % 8 for i in range(SLOTS))}
        if len(schedule) <= 2:
            variants.update(weights_value(weights) for weights in product((0, 1, 7), repeat=len(schedule)))
        for packed in sorted(variants):
            if name == "peak":
                rows.append((*base, packed))
            else:
                rows.append((*base, packed, (index + packed) % 16))
                if len(schedule) <= 1:
                    rows.append((*base, packed, (packed & 7)))
    valid = flatten(((-1, 1),), ((I64_MAX, I64_MIN), (1, 0), (0, 0)))
    valid_rows = [valid, flatten(((I64_MIN, I64_MAX),)), flatten(((0, 2), (2, 4)))]
    invalid_counts = [(count, *valid[1:]) for count in (I64_MIN, -1, SLOTS + 1, I64_MAX)]
    for base in valid_rows + invalid_counts:
        if name in ("coverage", "pairs"):
            rows.append(base)
        elif name == "peak":
            rows += [(*base, weight) for weight in (I64_MIN, -1, 0, 1, MAX_PACKED, MAX_PACKED + 1, I64_MAX)]
        else:
            rows += [(*base, weight, cap) for weight, cap in product(
                (I64_MIN, -1, 0, 1, MAX_PACKED, MAX_PACKED + 1, I64_MAX),
                (I64_MIN, -1, 0, 1, 28, I64_MAX),
            )]
    return list(dict.fromkeys(rows))


def harness(name, args, index):
    require(safe_arguments(name, args) and type(index) is int and 0 <= index < LIMIT,
            "unsafe interval harness argument")
    count, start, end = args[0], args[1:5], args[5:9]
    arrays = (f"[array: {', '.join(map(str, group))}]" for group in (start, end))
    arguments = ", ".join([str(count), *arrays, *map(str, args[9:])])
    label, binding = f"{PREFIX}{index}", f"answer_{index}"
    fields = "v[0], v[1], v[2]" if name == "pairs" else "v[0], v[1]"
    return (f"bind {binding} = sweep_{name}({arguments});\n"
            f'match on {binding} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')


def records(root=DIRECTORY):
    return load_manifest(root, FORMAT, safe_arguments, expected, MUTANTS)


def verify(archive, root=DIRECTORY):
    return replay_family(archive, root, records, candidates, expected, MUTANTS, harness, PREFIX, LIMIT,
                         "interval-sweep", "scarp-interval-sweep-native-evidence/v1")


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
