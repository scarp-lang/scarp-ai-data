"""Offline consistency check for the two v1 individual dataset CI reports.

This checks report contents against the checkout, not who ran the compiler
or whether the stated container ran. It does not promote any candidate.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from check_individual_batch import REPORT_FILENAME, check_all, expected_output, read
from check_individual_lookup import DATA, ROOT, check, require
from individual_record import case_source, no_duplicates, reject_nonfinite, source_sha256
from individual_compiler import BINARY_SHA256
from individual_properties import verify_properties
from individual_quality import mutations
from individual_runtime import PROBES, verify_probes

MAX_REPORT_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_BYTES = 65536
IDENTITY_KEYS = {"compiler", "binary_sha256", "image", "version_output"}


def fields(value, keys, label):
    require(isinstance(value, dict) and set(value) == keys, f"{label}: unexpected fields")


def array(value, size, label):
    require(isinstance(value, list) and len(value) == size, f"{label}: incomplete or additional rows")
    return value


def outcome(value, label):
    fields(value, {"exit_code", "stdout", "stderr"}, label)
    require(type(value["exit_code"]) is int, f"{label}: invalid exit code")
    for stream in ("stdout", "stderr"):
        text = value[stream]
        require(isinstance(text, str) and len(text.encode("utf-8")) <= MAX_OUTPUT_BYTES,
                f"{label}: invalid {stream}")
    return value


def identity(report, compiler, label):
    require(report["compiler"] == compiler, f"{label}: compiler pin mismatch")
    require(report["binary_sha256"] == BINARY_SHA256, f"{label}: binary checksum mismatch")
    require(isinstance(report["image"], str) and re.fullmatch(r"sha256:[0-9a-f]{64}", report["image"]),
            f"{label}: invalid container image identifier")
    version = outcome(report["version_output"], label + "/version")
    require(version["exit_code"] == 0 and version["stderr"] == "" and
            re.search(r"(?<![\w.-])" + re.escape(compiler["version"]) + r"(?![\w.-])", version["stdout"]),
            f"{label}: compiler version mismatch")


def explicit(path, data, report):
    label = path.stem
    require(report["task"] == data["id"], f"{label}: task mismatch")
    require(report["dataset_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest(),
            f"{label}: dataset checksum mismatch")
    cases = data["cases"]
    for plan, row in zip(cases, array(report["results"], len(cases), label), strict=True):
        name = f"{label}/{plan['id']}"
        if isinstance(row, dict):
            require("source_sha256" in row, f"{name}: missing source digest; regenerate live reports")
        fields(row, {"id", "source_sha256", "expected", "actual", "passed"}, name)
        require(row["id"] == plan["id"], f"{name}: case identity mismatch")
        require(row["source_sha256"] == source_sha256(case_source(data["reference"], plan)),
                f"{name}: case source checksum mismatch")
        require(outcome(row["expected"], name) == plan["expected"], f"{name}: expectation mismatch")
        require(row["passed"] is True and outcome(row["actual"], name) == plan["expected"],
                f"{name}: execution mismatch")
    return len(cases)


def behavioral(rows, observed):
    planned = [(data["id"], name, case, mutant) for path, data in rows
               for name, case, mutant in mutations(path.stem, data)]
    for (task, name, case, mutant), row in zip(planned, array(observed, len(planned), "mutants"), strict=True):
        label = f"{task}/{name}/{case['id']}"
        if isinstance(row, dict):
            require("source_sha256" in row, f"{label}: missing source digest; regenerate live reports")
        fields(row, {"task", "mutant", "case", "source_sha256", "expected", "actual", "behaviorally_rejected"}, label)
        require((row["task"], row["mutant"], row["case"]) == (task, name, case["id"]),
                f"{label}: mutant identity mismatch")
        require(row["source_sha256"] == source_sha256(case_source(mutant, case)),
                f"{label}: mutant source checksum mismatch")
        require(outcome(row["expected"], label) == case["expected"], f"{label}: expectation mismatch")
        actual = outcome(row["actual"], label)
        require(row["behaviorally_rejected"] is True and actual["exit_code"] == 0
                and actual["stderr"] == "" and actual["stdout"] != case["expected"]["stdout"],
                f"{label}: mutant was not behaviorally rejected")
    return len(planned)


def replay(first, rows, single, batch):
    task_keys = {"task", "dataset_sha256", "results"}
    fields(single, IDENTITY_KEYS | task_keys, "lookup report")
    require(type(batch) is dict and "runtime_probes" in batch,
            "batch report: missing atomic runtime probes; regenerate live reports")
    fields(batch, IDENTITY_KEYS | {"tasks", "mutations", "properties", "runtime_probes"}, "batch report")
    verify_probes(batch["runtime_probes"])
    for label, report in (("lookup report", single), ("batch report", batch)):
        identity(report, first[1]["compiler"], label)
    require(single["image"] == batch["image"], "reports identify different container images")
    require(single["version_output"] == batch["version_output"], "reports identify different version outcomes")
    count = explicit(*first, single)
    for (path, data), task in zip(rows, array(batch["tasks"], len(rows), "batch tasks"), strict=True):
        fields(task, task_keys, path.stem)
        count += explicit(path, data, task)
    all_rows = [first, *rows]
    mutation_count = behavioral(all_rows, batch["mutations"])
    properties = array(batch["properties"], len(all_rows), "properties")
    for task in properties:
        fields(task, {"task", "dataset_sha256", "case_count", "chunks"}, "property task")
        require(isinstance(task["chunks"], list), "expected property chunks")
    return count, mutation_count, verify_properties(all_rows, properties, expected_output)


def read_report(path):
    with path.open("rb") as doc:
        raw = doc.read(MAX_REPORT_BYTES + 1)
    require(len(raw) <= MAX_REPORT_BYTES, f"{path.name}: report too large")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates,
                      parse_constant=reject_nonfinite)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    try:
        first = read(DATA)
        check(first)
        cases, mutants, properties = replay(
            (DATA, first), check_all(),
            read_report(args.reports / "individual-safe-list-index.json"),
            read_report(args.reports / REPORT_FILENAME),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        parser.exit(1, f"individual report replay: {exc}\n")
    print(f"Offline replay: {cases} explicit cases, {mutants} rejected mutants, {properties} property cases.")
    print(f"Offline replay: {len(PROBES)} atomic runtime/control probes.")
    print("Contents matched; execution provenance and promotion were not verified.")


if __name__ == "__main__":
    main()
