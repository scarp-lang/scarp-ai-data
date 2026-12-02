"""Validate nine independent task records, then execute their cases with the pinned Scarp compiler."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import tarfile
import tempfile
import urllib.request
from fractions import Fraction
from pathlib import Path
from check_individual_lookup import check as check_first, no_duplicates, require
from individual_quality import render_harness, validate_learning, mutations
from individual_properties import run_properties, verify_properties

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "datasets/individual/0.0.8-alpha.1"
MAX_ARCHIVE = 32 * 1024 * 1024
TASKS = {
    "generic-map-lookup": 10, "safe-array-replace": 9,
    "layered-map-value": 9, "rename-map-key": 9,
    "first-match-position": 9, "median-three-integers": 12,
    "normalize-rational": 12, "generic-option-default": 9,
    "exact-factorial": 12,
}
def line(*values):
    return " ".join(str(x).lower() if type(x) is bool else str(x) for x in values) + "\n"

def option(value):
    return "none\n" if value is None else line("some", value)

def expected_output(slug, a):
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
    if slug == "normalize-rational":
        if a["d"] == 0: return "error zero_denominator\n"
        ratio = Fraction(a["n"], a["d"])
        return line("ok", ratio.numerator, ratio.denominator)
    if slug == "generic-option-default":
        return line("value", a["value"] if a["present"] else a["fallback"])
    if slug == "exact-factorial":
        return line("ok", math.factorial(a["n"])) if 0 <= a["n"] <= 100 else "error out_of_range\n"
    raise ValueError(slug)

def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)

def check_all():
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
        require(all(first["compiler"]["commit"] in ref for ref in data["provenance"]["syntax_references"]), "source pin")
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

def live_many(rows):
    pin = rows[0][1]["compiler"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive, binary = root / "scarp.tar.gz", root / "scarp"
        digest = hashlib.sha256()
        size = 0
        with urllib.request.urlopen(pin["archive_url"], timeout=30) as src, archive.open("wb") as out:
            while block := src.read(65536):
                size += len(block)
                require(size <= MAX_ARCHIVE, "archive too large")
                digest.update(block)
                out.write(block)
        require(digest.hexdigest() == pin["archive_sha256"], "archive hash mismatch")
        with tarfile.open(archive, "r:gz") as tar:
            members = [m for m in tar if Path(m.name).name == "scarp" and m.isfile()]
            require(len(members) == 1 and 0 < members[0].size <= MAX_ARCHIVE, "unexpected executable inventory")
            with tar.extractfile(members[0]) as src, binary.open("wb") as out:
                out.write(src.read(MAX_ARCHIVE + 1))
        binary.chmod(0o755)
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
                actual = execute(args, data["reference"] + "\n" + case["harness"])
                results.append({"id": case["id"], "expected": case["expected"], "actual": actual, "passed": actual == case["expected"]})
            reports.append({"task":data["id"], "dataset_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                            "results":results})
            passed = sum(r["passed"] for r in results)
            print(f'{data["id"]}: {passed}/{len(results)} live compiler cases passed')
        mutation_reports = []
        all_rows = [(DATA_DIR / "safe-list-index.json", read(DATA_DIR / "safe-list-index.json")), *rows]
        for path, data in all_rows:
            for name, case, mutant in mutations(path.stem, data):
                actual = execute(args, mutant + "\n" + case["harness"])
                killed = actual["exit_code"] == 0 and actual["stderr"] == "" and actual["stdout"] != case["expected"]["stdout"]
                mutation_reports.append({"task":data["id"], "mutant":name, "case":case["id"], "expected":case["expected"], "actual":actual, "behaviorally_rejected":killed})
                print(f'{data["id"]}/{name}: {"rejected" if killed else "NOT rejected"}')
        property_reports = run_properties(all_rows, expected_output, execute, args)
        report = {"properties":property_reports, "mutations":mutation_reports, "compiler":pin, "binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
                  "image":image, "version_output":version, "tasks":reports}
        out = ROOT / "reports" / "individual-batch-002-010.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        require(all(r["passed"] for task in reports for r in task["results"]), "one or more compiler cases failed")
        require(all(r["behaviorally_rejected"] for r in mutation_reports), "one or more mutants not behaviorally rejected")
        verified_count = verify_properties(all_rows, property_reports, expected_output)
        print(f"{verified_count} generated property cases verified against reproducible source and argument hashes")
        print(f'{len(mutation_reports)}/{len(mutation_reports)} incorrect implementations behaviorally rejected')
        print(f'{len(reports)} tasks, {sum(len(t["results"]) for t in reports)} live cases passed')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    rows = check_all()
    if args.live:
        live_many(rows)
