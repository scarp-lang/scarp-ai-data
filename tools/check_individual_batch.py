"""Validate registered task records, then execute their cases with the pinned Scarp compiler."""
import argparse
from collections import Counter
import hashlib
import json
import itertools
import math
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path
from individual_compiler import prepare_compiler
from check_individual_lookup import check as check_first, require
from individual_record import case_source, check_inventory, read_record as read, source_sha256
from individual_quality import render_harness, validate_learning, mutations
from individual_properties import run_properties, verify_properties
from individual_runtime import run_probes, verify_probes

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "datasets/individual/0.0.8-alpha.1"
REPORT_FILENAME = "individual-batch.json"
import individual_sequence_algorithms as sequence_algorithms
import individual_exact_graphs as exact_graphs
import individual_exact_geometry as exact_geometry
import individual_exact_counting as exact_counting
import individual_exact_transformations as exact_transformations
import individual_exact_optimization as exact_optimization
import individual_exact_witnesses as exact_witnesses
import individual_exact_combinatorics as exact_combinatorics
import individual_exact_sweeps as exact_sweeps

TASKS = {
    **sequence_algorithms.TASKS,
    "generic-map-lookup": 10, "safe-array-replace": 9,
    "layered-map-value": 9, "rename-map-key": 9,
    "first-match-position": 9, "median-three-integers": 12,
    "normalize-rational": 12, "exact-continued-fraction": 16, "generic-option-default": 9,
    "exact-factorial": 12, "exact-polynomial-value-derivative": 15, "encode-integer-runs": 12, "merge-sorted-runs": 10,
    "sorted-equal-range": 12, "longest-nondecreasing-span": 12,
    "next-greater-index": 12, "earliest-longest-increasing-subsequence": 14,
    "maximum-circular-sum": 14, "exact-binomial": 15, "weighted-interval-schedule": 14,
    "stable-two-key-order": 12,
    "modular-prefix-sums": 12,
    "unicode-common-prefix": 12,
    "minimum-grid-route": 12,
    "rotate-list-signed": 12,
    "closed-missing-intervals": 12, "sorted-multiset-intersection": 12,
    **exact_graphs.TASKS,
    **exact_geometry.TASKS,
    **exact_counting.TASKS,
    **exact_transformations.TASKS,
    **exact_optimization.TASKS,
    **exact_witnesses.TASKS,
    **exact_combinatorics.TASKS,
    **exact_sweeps.TASKS,
}
def line(*values):
    return " ".join(str(x).lower() if type(x) is bool else str(x) for x in values) + "\n"

def option(value):
    return "none\n" if value is None else line("some", value)

def expected_output(slug, a):
    if slug in exact_sweeps.TASKS:
        return exact_sweeps.expected_output(slug, a)
    if slug in exact_combinatorics.TASKS:
        return exact_combinatorics.expected_output(slug, a)
    if slug in exact_witnesses.TASKS:
        return exact_witnesses.expected_output(slug, a)
    if slug in exact_optimization.TASKS:
        return exact_optimization.expected_output(slug, a)
    if slug in exact_transformations.TASKS:
        return exact_transformations.expected_output(slug, a)
    if slug in exact_counting.TASKS:
        return exact_counting.expected_output(slug, a)
    if slug in exact_geometry.TASKS:
        return exact_geometry.expected_output(slug, a)
    if slug in exact_graphs.TASKS:
        return exact_graphs.expected_output(slug, a)
    if slug in sequence_algorithms.TASKS:
        return sequence_algorithms.expected_output(slug, a)
    if slug == "generic-map-lookup":
        return option(dict(a["xs"]).get(a["key"]))
    if slug == "safe-array-replace":
        i = int(a["i"])
        if not 0 <= i < 3: return "none\n"
        out = list(a["xs"])
        out[i] = a["v"]
        return line("some", *out)
    if slug == "layered-map-value":
        combined = dict(a["s"])
        combined.update(dict(a["p"]))
        return option(combined.get(a["key"]))
    if slug == "rename-map-key":
        original = dict(a["xs"])
        old, new = a["old"], a["next"]
        if old not in original: return "error missing\n"
        if old != new and new in original: return "error collision\n"
        result = dict(original)
        result[new] = result.pop(old)
        keys = list(dict.fromkeys([*original, old, new, "__absent__"]))
        require(len(result) == len(original), "rename cardinality")
        return line("ok", len(result)) + "".join(option(result.get(k)) for k in keys)
    if slug == "first-match-position":
        indices = [i for i, v in enumerate(a["xs"]) if v == a["target"]]
        return option(min(indices) if indices else None)
    if slug == "median-three-integers":
        return line(sorted(map(int, a["values"]))[1])
    if slug == "exact-continued-fraction":
        values = list(map(int, a["coefficients"]))
        if not values:
            return "error empty\n"
        if any(c <= 0 for c in values[1:]) or (len(values) > 1 and values[-1] == 1):
            return "error noncanonical\n"
        # Forward matrix composition of the maps x -> c + 1/x:
        # right-multiply the accumulator by each factor in order.
        upper_left, upper_right, lower_left, lower_right = 1, 0, 0, 1
        for coefficient in values:
            upper_left, upper_right = upper_left * coefficient + upper_right, upper_left
            lower_left, lower_right = lower_left * coefficient + lower_right, lower_left
        return line("ok", upper_left, lower_left)
    if slug == "normalize-rational":
        if a["d"] == 0: return "error zero_denominator\n"
        ratio = Fraction(a["n"], a["d"])
        return line("ok", ratio.numerator, ratio.denominator)
    if slug == "generic-option-default":
        return line("value", a["value"] if a["present"] else a["fallback"])
    if slug == "exact-polynomial-value-derivative":
        coefficients = list(map(int, a["coefficients"]))
        x = int(a["x"])
        # Exact monomial sums are independent of coupled Horner updates.
        value = sum(c * x**power for power, c in enumerate(coefficients))
        derivative = sum(power * c * x**(power - 1)
                         for power, c in enumerate(coefficients) if power > 0)
        return line(value, derivative)
    if slug == "exact-factorial":
        return line("ok", math.factorial(a["n"])) if 0 <= a["n"] <= 100 else "error out_of_range\n"
    if slug == "encode-integer-runs":
        runs = [(value, sum(1 for _ in group)) for value, group in itertools.groupby(a["xs"])]
        return line(len(runs)) + "".join(line(value, count) for value, count in runs)
    if slug == "merge-sorted-runs":
        # Stable sorting the whole concatenation is intentionally independent
        # from the two-pointer merge in the authored Scarp reference.
        merged = sorted([*a["left"], *a["right"]], key=lambda row: int(row[0]))
        return line(len(merged)) + "".join(line(key, value) for key, value in merged)
    if slug == "sorted-equal-range":
        values = list(map(int, a["xs"]))
        target = int(a["target"])
        # Count the qualifying prefixes independently of the Scarp searches.
        return line(sum(value < target for value in values),
                    sum(value <= target for value in values))
    if slug == "longest-nondecreasing-span":
        values = list(map(int, a["xs"]))
        # Enumerate candidate spans independently of the linear Scarp scan.
        for width in range(len(values), 0, -1):
            for start in range(len(values) - width + 1):
                end = start + width
                if all(values[i - 1] <= values[i] for i in range(start + 1, end)):
                    return line(start, end)
        return line(0, 0)
    if slug == "sorted-multiset-intersection":
        left, right = (Counter(map(int, a[side])) for side in ("left", "right"))
        common = sorted((left & right).elements())
        return str(len(common)) + "\n" + "".join(f"{value}\n" for value in common)
    if slug == "closed-missing-intervals":
        lower, upper = int(a["lower"]), int(a["upper"])
        # Unbounded Python sentinels pair consecutive occupied points;
        # Scarp walks the sorted input without out-of-domain sentinels.
        occupied = sorted({int(raw) for raw in a["xs"] if lower <= int(raw) <= upper})
        marked = [lower - 1, *occupied, upper + 1]
        gaps = [(left + 1, right - 1) for left, right in zip(marked, marked[1:])
                if right - left > 1]
        return line(len(gaps)) + "".join(line(start, end) for start, end in gaps)
    if slug == "rotate-list-signed":
        values = a["xs"]
        # Slice around a cut rather than simulating the circular Scarp scan.
        cut = -int(a["offset"]) % len(values) if values else 0
        return line(len(values)) + "".join(line(v) for v in values[cut:] + values[:cut])
    if slug == "minimum-grid-route":
        height, width, xs = a["height"], a["width"], a["cells"]
        # Enumerate positions of down-steps. No dynamic-programming recurrence
        # is shared with the authored Scarp program.
        scores = []
        for down_steps in itertools.combinations(range(height + width - 2), height - 1):
            row, col, cost = 0, 0, xs[0]
            for step in range(height + width - 2):
                if step in down_steps:
                    row += 1
                else:
                    col += 1
                cost += xs[row * width + col]
            scores.append(cost)
        return line(min(scores))
    if slug == "unicode-common-prefix":
        texts = a["texts"]
        # In code-point lexical order, all middle entries lie between the
        # extremes and must share their common prefix. No length-shrink scan.
        prefix = ""
        if texts:
            for left, right in zip(min(texts), max(texts)):
                if left != right:
                    break
                prefix += left
        return line(len(prefix)) + line(prefix)
    if slug == "modular-prefix-sums":
        modulus = int(a["modulus"])
        source = list(map(int, a["xs"]))
        # Ground truth uses Python's exact, unreduced prefixes.
        prefixes = itertools.accumulate(source)
        return line(len(source)) + "".join(line(prefix % modulus) for prefix in prefixes)
    if slug == "stable-two-key-order":
        # Python's stable sort orders the entire index stream. Python can
        # negate i64::MIN; the Scarp implementation compares in reverse.
        rows = a["jobs"]
        order = sorted(range(len(rows)), key=lambda i: (int(rows[i][0]), -int(rows[i][1])))
        return line(len(order)) + "".join(line(index) for index in order)
    if slug == "earliest-longest-increasing-subsequence":
        values = list(map(int, a["xs"]))
        # Enumerate index combinations in lexical order at each length.
        # The first valid combination is the canonical witness.
        for length in range(len(values), -1, -1):
            for indices in itertools.combinations(range(len(values)), length):
                if all(values[i] < values[j] for i, j in zip(indices, indices[1:])):
                    return line(length) + "".join(line(i) for i in indices)
        raise AssertionError("an empty subsequence is always feasible")
    if slug == "weighted-interval-schedule":
        jobs = [tuple(map(int, row)) for row in a["jobs"]]
        # Test each subset directly rather than sorting for prefix DP.
        # Half-open intervals touching at a boundary are compatible.
        best = 0
        for count in range(1, len(jobs) + 1):
            for subset in itertools.combinations(jobs, count):
                if all(b <= c or d <= a for (a, b, _), (c, d, _) in itertools.combinations(subset, 2)):
                    best = max(best, sum(weight for _, _, weight in subset))
        return line(best)
    if slug == "maximum-circular-sum":
        values = list(map(int, a["xs"]))
        if not values:
            return "none\n"
        # Directly enumerate every allowed start/length. This does not
        # assume the wrap-via-complement identity implemented in Scarp.
        doubled = values * 2
        best = max(
            sum(doubled[start:start + length])
            for start in range(len(values))
            for length in range(1, len(values) + 1)
        )
        return option(best)
    if slug == "exact-binomial":
        n, k = int(a["n"]), int(a["k"])
        if not 0 <= k <= n <= 200:
            return "error out_of_range\n"
        return line("ok", math.comb(n, k))
    if slug == "next-greater-index":
        values = list(map(int, a["xs"]))
        # A forward suffix search is independent of the Scarp reverse frontier.
        answers = [next((j for j in range(i + 1, len(values)) if values[j] > x), -1)
                   for i, x in enumerate(values)]
        return line(len(values)) + "".join(line(j) for j in answers)
    raise ValueError(slug)

def check_all():
    check_inventory(DATA_DIR, {"safe-list-index", *TASKS})
    first = read(DATA_DIR / "safe-list-index.json")
    check_first(first)
    validate_learning(first)
    rows = []
    seen = {first["id"]}
    for slug, count in TASKS.items():
        path = DATA_DIR / (slug + ".json")
        data = read(path)
        require(data["format"] == first["format"], "format")
        require(data["id"] == "scarp-task-" + slug and data["id"] not in seen, "identity")
        seen.add(data["id"])
        require(data["compiler"] == first["compiler"], "compiler pin")
        require(data["license_status"] == "pending_review" and data["validation"] == {"status":"pending"}, "review gates")
        require(data["intended_use"] == "curated_training_candidate", "intended use")
        require(data["reference"].startswith(data["signature"] + " {"), "signature")
        validate_learning(data)
        require(len(data["cases"]) == count, "case count")
        ids, args = set(), set()
        for case in data["cases"]:
            label = case["id"]
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in ids, "case id")
            ids.add(label)
            arg = json.dumps(case["arguments"], sort_keys=True, ensure_ascii=False)
            require(arg not in args, "duplicate case arguments")
            args.add(arg)
            require(case["harness"] == render_harness(slug, case["arguments"]), f"{slug}/{label}: harness does not encode declared arguments")
            expected = {"exit_code":0, "stdout":expected_output(slug, case["arguments"]), "stderr":""}
            require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{slug}/{label}: oracle mismatch")

        print(f"{slug}: {count} independent expected outputs checked")
        rows.append((path, data))
    return rows

def live_many(rows, local_archive=None):
    pin = rows[0][1]["compiler"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        binary = prepare_compiler(root, pin, local_archive)
        subprocess.run(["docker", "pull", "--platform", "linux/amd64", "ubuntu:24.04"], check=True, timeout=180)
        image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", "ubuntu:24.04"], text=True, timeout=30).strip()
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", image) is not None, "image identity")
        def execute(args, source=None):
            import uuid
            name = "scarp-individual-" + uuid.uuid4().hex
            cmd = ["docker", "run", "--rm", "--name", name, "--pull=never", "--platform", "linux/amd64",
                   "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                   "--pids-limit=32", "--memory=256m", "--memory-swap=256m", "--cpus=1",
                   "--log-driver=none", "--user=65534:65534",
                   "--mount", f"type=bind,source={binary},target=/scarp,readonly"]
            if source is not None:
                program = root / "input.srp"
                program.write_bytes(source.encode("utf-8"))
                program.chmod(0o644)
                cmd += ["--mount", f"type=bind,source={program},target=/input.srp,readonly"]
            try:
                result = subprocess.run(cmd + [image, "/scarp", *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
                require(len(result.stdout) <= 65536 and len(result.stderr) <= 65536, "output too large")
                return {"exit_code": result.returncode, "stdout": result.stdout.decode("utf-8"), "stderr": result.stderr.decode("utf-8")}
            finally:
                subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        version = execute(["--version"])
        require(version["exit_code"] == 0 and re.search(r"(?<![\w.-])" + re.escape(pin["version"]) + r"(?![\w.-])", version["stdout"]), f"compiler version mismatch: {version}")
        args = ["exec", "--max-steps", "100000", "--", "/input.srp"]
        require(execute(args, "print(42);\n") == {"exit_code": 0, "stdout": "42\n", "stderr": ""}, "compiler smoke test failed")
        reports = []
        for path, data in rows:
            results = []
            for case in data["cases"]:
                source = case_source(data["reference"], case)
                actual = execute(args, source)
                results.append({"id": case["id"], "source_sha256": source_sha256(source),
                                "expected": case["expected"], "actual": actual, "passed": actual == case["expected"]})
            reports.append({"task":data["id"], "dataset_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                            "results":results})
            passed = sum(r["passed"] for r in results)
            print(f'{data["id"]}: {passed}/{len(results)} live compiler cases passed')
        mutation_reports = []
        all_rows = [(DATA_DIR / "safe-list-index.json", read(DATA_DIR / "safe-list-index.json")), *rows]
        for path, data in all_rows:
            for name, case, mutant in mutations(path.stem, data):
                source = case_source(mutant, case)
                actual = execute(args, source)
                killed = actual["exit_code"] == 0 and actual["stderr"] == "" and actual["stdout"] != case["expected"]["stdout"]
                mutation_reports.append({"task": data["id"], "mutant": name, "case": case["id"],
                                         "source_sha256": source_sha256(source), "expected": case["expected"],
                                         "actual": actual, "behaviorally_rejected": killed})
                print(f'{data["id"]}/{name}: {"rejected" if killed else "NOT rejected"}')
        property_reports = run_properties(all_rows, expected_output, execute, args)
        runtime_probes = run_probes(execute)
        report = {"runtime_probes": runtime_probes, "properties":property_reports, "mutations":mutation_reports, "compiler":pin, "binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
                  "image":image, "version_output":version, "tasks":reports}
        out = ROOT / "reports" / REPORT_FILENAME
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        require(all(r["passed"] for task in reports for r in task["results"]), "one or more compiler cases failed")
        require(all(r["behaviorally_rejected"] for r in mutation_reports), "one or more mutants not behaviorally rejected")
        print(f"{verify_probes(runtime_probes)} atomic runtime/control probes passed")
        verified_count = verify_properties(all_rows, property_reports, expected_output)
        print(f"{verified_count} generated property cases verified against reproducible source and argument hashes")
        print(f'{len(mutation_reports)}/{len(mutation_reports)} incorrect implementations behaviorally rejected')
        print(f'{len(reports)} tasks, {sum(len(t["results"]) for t in reports)} live cases passed')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--archive", type=Path, help="Use a local copy of the SHA-256 pinned release archive")
    args = parser.parse_args()
    if args.archive is not None and not args.live:
        parser.error("--archive requires --live")
    rows = check_all()
    if args.live:
        live_many(rows, args.archive)
