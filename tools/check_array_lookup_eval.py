"""Replay the review-only fixed-array evaluation corpus using Scarp alpha.4."""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "datasets/evaluation/fixed-array-lookup-alpha4.json"
VERSION = "0.0.8-alpha.4"
RELEASE_ARCHIVE_SHA256 = "e5e7c2c781605f2e970bbfcefa3622666a8c860c73e68648059e2a3ccbe5751e"


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_cases(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if (data["format"], data["version"], data["status"]) != (
        "scarp-evaluation-v1", VERSION, "review_only"
    ) or data["linux_archive_sha256"] != RELEASE_ARCHIVE_SHA256:
        raise ValueError("wrong dataset or compiler pin")
    ids, sources = set(), set()
    for case in data["cases"]:
        case_id = case["id"]
        source = case["source"]
        if not re.fullmatch(r"[a-z][a-z0-9_]*", case_id) or case_id in ids:
            raise ValueError(f"invalid or duplicate case id: {case_id}")
        if not source.strip() or source in sources or len(source.encode()) > 8192:
            raise ValueError(f"invalid or duplicate source: {case_id}")
        ids.add(case_id)
        sources.add(source)
        expected = case["expected"]
        code = expected["diagnostic"]
        if code is not None and not re.fullmatch(r"E[0-9]{4}", code):
            raise ValueError(f"invalid diagnostic: {case_id}")
        exit_code = expected["exit"]
        if type(exit_code) is not int or exit_code != (1 if code else 0):
            raise ValueError(f"inconsistent diagnostic and exit code: {case_id}")
        if not isinstance(expected["stdout"], str):
            raise ValueError(f"invalid stdout: {case_id}")
    if not ids:
        raise ValueError("empty evaluation")
    return data["cases"]


def check_binary(binary):
    result = subprocess.run(
        [binary, "--version"], capture_output=True, text=True, timeout=5, check=True
    )
    if result.stdout.strip() != f"scarp {VERSION}":
        raise ValueError(f"expected Scarp {VERSION}, got {result.stdout.strip()!r}")


def observed(result):
    stderr = result.stderr.decode("utf-8")
    code = None
    if stderr:
        diagnostic = json.loads(stderr, object_pairs_hook=unique_object)
        if diagnostic["schema_version"] != 1 or diagnostic["severity"] != "error":
            raise ValueError("unexpected diagnostic schema")
        code = diagnostic["code"]
        if not isinstance(code, str):
            raise ValueError("uncoded error")
    return {"exit": result.returncode, "stdout": result.stdout.decode("utf-8"), "diagnostic": code}


def replay(binary, cases):
    check_binary(binary)
    verified = []
    with tempfile.TemporaryDirectory(prefix="scarp-fixed-array-eval-") as temp:
        root = Path(temp)
        source = root / "case.srp"
        for case in cases:
            source.write_bytes(case["source"].encode("utf-8"))
            result = subprocess.run(
                [binary, "exec", "--diagnostic-format=json", "--max-steps", "10000", source],
                cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
            )
            got = observed(result)
            if got != case["expected"]:
                raise ValueError(f'{case["id"]}: expected {case["expected"]!r}, got {got!r}')
            verified.append(case["id"])
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scarp", type=Path, help="Path to the checksum-verified Linux Scarp binary")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    binary = args.scarp.resolve(strict=True)
    passed = replay(binary, load_cases(DATA))
    report = {
        "version": VERSION,
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "verified_cases": passed,
    }
    if args.report:
        with args.report.open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    print(f"{len(passed)} Scarp evaluation cases passed")


if __name__ == "__main__":
    main()
