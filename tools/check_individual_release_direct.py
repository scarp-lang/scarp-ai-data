"""Run or replay native Linux evidence for the pinned individual-task release.

Use a local official archive and a trusted checkout. Native runs are not
container-isolated, do not attest execution, and cannot promote candidates.
This report is deliberately separate from the existing Docker CI reports.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import selectors
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from check_individual_batch import check_all, expected_output
from check_individual_lookup import DATA, check
from individual_compiler import BINARY_SHA256, check_pin, prepare_compiler, require
from individual_properties import matches_outcome, run_properties, verify_properties
from individual_quality import mutations, validate_learning
from individual_record import case_source, read_record, source_sha256
from individual_runtime import run_probes, verify_probes
from replay_individual_reports import (
    MAX_OUTPUT_BYTES, MAX_REPORT_BYTES, array, behavioral, explicit, fields, outcome, read_report,
)

SCHEMA = "scarp-individual-native-release/v1"
VERSION_ARGS = ("--version",)
MAX_STEPS = 100000
EXEC_ARGS = ("exec", "--max-steps", str(MAX_STEPS), "--", "/input.srp")
DIAGNOSTIC_ARGS = ("exec", "--diagnostic-format=json", *EXEC_ARGS[1:])
MAX_SOURCE_BYTES = 1024 * 1024
PROCESS_TIMEOUT = 15
MODE = {
    "kind": "native-direct",
    "platform": "linux/x86_64",
    "isolation": "none",
    "archive_source": "local-pinned-release",
    "execution_timeout_seconds": PROCESS_TIMEOUT,
    "max_steps_per_execution": MAX_STEPS,
    "max_source_bytes": MAX_SOURCE_BYTES,
    "output_bytes_per_stream": MAX_OUTPUT_BYTES,
}
SMOKE_SOURCE = "print(42);\n"
SMOKE_EXPECTED = {"exit_code": 0, "stdout": "42\n", "stderr": ""}
TASK_KEYS = {"task", "dataset_sha256", "results"}


def require_linux():
    require(sys.platform == "linux" and platform.machine().lower() in {"x86_64", "amd64"},
            "native release execution requires Linux x86-64; offline replay is platform independent")


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("native compiler exceeded its wall-clock limit")
    return seconds


def invoke(argv, directory, *, timeout=PROCESS_TIMEOUT, output_limit=MAX_OUTPUT_BYTES):
    """Collect both streams with bounded memory and a shared execution deadline."""
    output = {"stdout": bytearray(), "stderr": bytearray()}
    directory = str(directory)
    env = {"LC_ALL": "C", "LANG": "C", "HOME": directory, "TMPDIR": directory}
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        argv, cwd=directory, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as proc:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ, "stdout")
                selector.register(proc.stderr, selectors.EVENT_READ, "stderr")
                while selector.get_map():
                    for key, _ in selector.select(remaining(deadline)):
                        stream = key.data
                        unread_limit = output_limit + 1 - len(output[stream])
                        block = os.read(key.fd, min(8192, unread_limit))
                        if not block:
                            selector.unregister(key.fileobj)
                            continue
                        output[stream].extend(block)
                        require(len(output[stream]) <= output_limit,
                                f"native compiler {stream} exceeded its byte limit")
            try:
                status = proc.wait(timeout=remaining(deadline))
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError("native compiler exceeded its wall-clock limit") from exc
        except BaseException:
            proc.kill()
            proc.wait()
            raise
    return {"exit_code": status, **{name: raw.decode("utf-8") for name, raw in output.items()}}


def native_executor(binary, directory):
    source_path = directory / "input.srp"

    def execute(args, source=None):
        args = tuple(args)
        if source is None:
            require(args == VERSION_ARGS, "native compiler version invocation only")
            return invoke([binary, *args], directory)
        require(args in (EXEC_ARGS, DIAGNOSTIC_ARGS), "unexpected native compiler arguments")
        encoded = source.encode("utf-8")
        require(len(encoded) <= MAX_SOURCE_BYTES, "native source exceeded its byte limit")
        source_path.write_bytes(encoded)
        return invoke([binary, *args[:-1], "./input.srp"], directory)

    return execute


def load_rows():
    first = read_record(DATA)
    check(first)
    validate_learning(first)
    return [(DATA, first), *check_all()]


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version_matches(value, compiler):
    version = re.escape(compiler["version"])
    return (value["exit_code"] == 0 and value["stderr"] == ""
            and re.search(r"(?<![\w.-])" + version + r"(?![\w.-])", value["stdout"]) is not None)


def explicit_evidence(rows, execute):
    for path, record in rows:
        results = []
        for case in record["cases"]:
            source = case_source(record["reference"], case)
            actual = execute(EXEC_ARGS, source)
            results.append({
                "id": case["id"], "source_sha256": source_sha256(source),
                "expected": case["expected"], "actual": actual,
                "passed": matches_outcome(actual, case["expected"]),
            })
        yield {"task": record["id"], "dataset_sha256": file_digest(path), "results": results}


def mutation_evidence(rows, execute):
    for path, record in rows:
        for name, case, mutant in mutations(path.stem, record):
            source = case_source(mutant, case)
            actual = execute(EXEC_ARGS, source)
            rejected = (type(actual["exit_code"]) is int and actual["exit_code"] == 0
                        and actual["stderr"] == "" and actual["stdout"] != case["expected"]["stdout"])
            yield {
                "task": record["id"], "mutant": name, "case": case["id"],
                "source_sha256": source_sha256(source), "expected": case["expected"], "actual": actual,
                "behaviorally_rejected": rejected,
            }


def collect(rows, execute):
    compiler = rows[0][1]["compiler"]
    before = [file_digest(path) for path, _ in rows]
    version = execute(VERSION_ARGS)
    require(version_matches(version, compiler), "native compiler version mismatch")
    smoke = execute(EXEC_ARGS, SMOKE_SOURCE)
    require(matches_outcome(smoke, SMOKE_EXPECTED), "native compiler smoke failure")
    report = {
        "schema": SCHEMA, "execution": dict(MODE), "compiler": compiler,
        "binary_sha256": BINARY_SHA256, "version_output": version,
        "smoke": {"source_sha256": source_sha256(SMOKE_SOURCE), "actual": smoke},
        "tasks": list(explicit_evidence(rows, execute)),
        "mutations": list(mutation_evidence(rows, execute)),
        "properties": run_properties(rows, expected_output, execute, EXEC_ARGS),
        "runtime_probes": run_probes(execute),
    }
    require(before == [file_digest(path) for path, _ in rows], "dataset changed during native run")
    return report


def replay(rows, report):
    """Validate native report against the checkout, not provenance of the run."""
    fields(report, {"schema", "execution", "compiler", "binary_sha256", "version_output",
                    "smoke", "tasks", "mutations", "properties", "runtime_probes"}, "native report")
    require(report["schema"] == SCHEMA, "unexpected native report schema")
    fields(report["execution"], MODE.keys(), "native execution")
    require(all(type(report["execution"][k]) is type(v) and report["execution"][k] == v
                for k, v in MODE.items()), "native execution policy mismatch")
    compiler = rows[0][1]["compiler"]
    check_pin(report["compiler"])
    require(report["compiler"] == compiler, "native report compiler pin mismatch")
    require(report["binary_sha256"] == BINARY_SHA256, "native report executable checksum mismatch")
    require(version_matches(outcome(report["version_output"], "native version"), compiler),
            "native compiler version mismatch")
    smoke = report["smoke"]
    fields(smoke, {"source_sha256", "actual"}, "native smoke")
    require(smoke["source_sha256"] == source_sha256(SMOKE_SOURCE), "native smoke source mismatch")
    require(outcome(smoke["actual"], "native smoke") == SMOKE_EXPECTED, "native smoke outcome mismatch")

    tasks = array(report["tasks"], len(rows), "native explicit tasks")
    count = 0
    for (path, record), task in zip(rows, tasks, strict=True):
        fields(task, TASK_KEYS, path.stem)
        count += explicit(path, record, task)
    mutations_count = behavioral(rows, report["mutations"])
    property_tasks = array(report["properties"], len(rows), "native property tasks")
    for task in property_tasks:
        fields(task, {"task", "dataset_sha256", "case_count", "chunks"}, "native property task")
        require(type(task["chunks"]) is list, "expected native property chunks")
    return (
        count, mutations_count, verify_properties(rows, property_tasks, expected_output),
        verify_probes(report["runtime_probes"]),
    )


def write_report(path, report):
    """Publish a tested report atomically without replacing any previous file."""
    parent = path.parent
    payload = (json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    require(len(payload) <= MAX_REPORT_BYTES, "native report too large")
    with tempfile.NamedTemporaryFile(prefix=".native-report-", dir=parent, delete=False) as pending:
        scratch = Path(pending.name)
        try:
            pending.write(payload)
            pending.flush()
            os.fsync(pending.fileno())
            pending.close()
            os.link(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


def run_release(path, archive):
    require_linux()
    require(path.parent.is_dir(), "native report parent directory does not exist")
    require(not (path.exists() or path.is_symlink()), "native report already exists; choose a new path")
    rows = load_rows()
    with tempfile.TemporaryDirectory(prefix="scarp-native-release-") as name:
        directory = Path(name)
        compiler = rows[0][1]["compiler"]
        binary = prepare_compiler(directory, compiler, archive)
        report = collect(rows, native_executor(binary, directory))
    # Validate against a second inventory read, not only the in-memory run plan.
    counters = replay(load_rows(), report)
    write_report(path, report)
    return counters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="execute the pinned Linux binary and write native evidence")
    run.add_argument("--archive", required=True, type=Path, help="local SHA-256 pinned release archive")
    run.add_argument("--report", required=True, type=Path, help="new JSON report path; parent must exist")
    verify = commands.add_parser("replay", help="check native evidence against current records without executing")
    verify.add_argument("--report", required=True, type=Path, help="existing native JSON report")
    args = parser.parse_args()
    try:
        if args.command == "run":
            print("Native execution is not a sandbox. Use only a trusted checkout.", file=sys.stderr)
            results = run_release(args.report, args.archive)
        else:
            results = replay(load_rows(), read_report(args.report))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
            subprocess.SubprocessError) as exc:
        parser.exit(1, f"individual native release: {exc}\n")
    count, mutants, properties, probes = results
    print(f"Native evidence: {count} explicit cases, {mutants} rejected mutants, "
          f"{properties} properties, {probes} runtime probes.")


if __name__ == "__main__":
    main()
