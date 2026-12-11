#!/usr/bin/env python3
"""Replay a fixed historical starter corpus against two pinned official compilers."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("config/starter-compatibility.json")
CORPUS = Path("datasets/individual/0.0.8-alpha.1")
TARGET = "x86_64-unknown-linux-gnu"
VERSIONS = ("0.0.8-alpha.1", "0.0.8-alpha.2")
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_BINARY_BYTES = 16 * 1024 * 1024
MAX_RECORD_BYTES = 256 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
MAX_STEPS = 100_000
TIMEOUT_SECONDS = 10
SCOPE = "runtime_compatibility_only_no_record_promotion"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def read_bounded(path, cap):
    with path.open("rb") as source:
        content = source.read(cap + 1)
    require(len(content) <= cap, f"{path.name}: file exceeds byte limit")
    return content


def unique_object(items):
    result = {}
    for key, value in items:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_json(content):
    return json.loads(content.decode("utf-8"), object_pairs_hook=unique_object)


def is_sha(value, size=64):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{%d}" % size, value) is not None


def load_manifest(root=ROOT):
    raw = read_bounded(root / MANIFEST, MAX_RECORD_BYTES)
    data = parse_json(raw)
    require(isinstance(data, dict), "manifest must be a JSON object")
    require(data["format"] == "scarp-starter-compatibility/v1", "unknown manifest format")
    require(data["target"] == TARGET, "unsupported compiler target")
    corpus = data["corpus"]
    require(isinstance(corpus, dict), "invalid corpus object")
    require(corpus["directory"] == CORPUS.as_posix(), "not the historical starter directory")
    require(corpus["declared_compiler"] == VERSIONS[0], "not the historical compiler pin")
    require(is_sha(corpus["revision"], 40), "invalid corpus source revision")
    records = corpus["records"]
    require(isinstance(records, dict) and len(records) == 10, "expected exactly ten historical pinned records")
    for name, row in records.items():
        require(re.fullmatch(r"[a-z][a-z0-9-]*\.json", name), "invalid pinned record name")
        require(isinstance(row, dict), f"{name}: invalid record pin")
        require(is_sha(row["sha256"]), f"{name}: invalid record digest")
        require(type(row["case_count"]) is int and row["case_count"] > 0, f"{name}: invalid case count")
    require(sum(row["case_count"] for row in records.values()) == 112, "expected 112 pinned cases")
    releases = data["releases"]
    require(isinstance(releases, list) and all(isinstance(r, dict) for r in releases) and
            tuple(row["version"] for row in releases) == VERSIONS, "invalid release pair")
    for release in releases:
        version = release["version"]
        url = f"https://github.com/scarp-lang/scarp/releases/download/v{version}/scarp-{version}-{TARGET}.tar.gz"
        require(release["archive_url"] == url, f"{version}: not the official archive URL")
        require(is_sha(release["commit"], 40), f"{version}: invalid compiler commit")
        for key in ("archive_sha256", "binary_sha256"):
            require(is_sha(release[key]), f"{version}: invalid {key}")
    return data, sha256(raw)


def prepare_cases(root, corpus, historical_release):
    fixtures = []
    records = corpus["records"]
    # Explicit pin list: never execute new or merely nearby candidate files.
    for name, pin in sorted(records.items()):
        raw = read_bounded(root / CORPUS / name, MAX_RECORD_BYTES)
        require(sha256(raw) == pin["sha256"], f"{name}: exact record digest mismatch")
        data = parse_json(raw)
        task = "scarp-task-" + Path(name).stem
        require(data["format"] == "scarp-individual-task/v1" and data["id"] == task and
                data["intended_use"] == "curated_training_candidate",
                f"{name}: unexpected historical record type or identity")
        require(data["license_status"] == "pending_review" and data["validation"] == {"status": "pending"},
                f"{name}: historical review status changed")
        expected_pin = {k: historical_release[k] for k in ("version", "commit", "archive_url", "archive_sha256")}
        require(data["compiler"] == expected_pin, f"{name}: historical release pin changed")
        require(len(data["cases"]) == pin["case_count"], f"{name}: unexpected historical case count")
        ids = set()
        for case in data["cases"]:
            label = case["id"]
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in ids, f"{name}: invalid case ID")
            ids.add(label)
            expect = case["expected"]
            require(set(expect) == {"exit_code", "stdout", "stderr"} and
                    type(expect["exit_code"]) is int and isinstance(expect["stdout"], str) and
                    isinstance(expect["stderr"], str), f"{task}/{label}: invalid output contract")
            source = (data["reference"] + "\n" + case["harness"]).encode("utf-8")
            fixtures.append((task, label, source, expect))
    return fixtures


def read_member(tar, name, cap):
    members = [m for m in tar.getmembers() if m.name == name]
    require(len(members) == 1 and members[0].isfile() and 0 < members[0].size <= cap,
            f"{name}: expected exactly one bounded regular archive member")
    with tar.extractfile(members[0]) as source:
        value = source.read(cap + 1)
    require(len(value) == members[0].size, f"{name}: truncated archive member")
    return value


def build_identity(raw):
    pairs = []
    for line in raw.decode("utf-8").splitlines():
        name, sep, value = line.partition("=")
        require(sep and name and value, "malformed BUILD-INFO.txt")
        pairs.append((name, value))
    return unique_object(pairs)


def prepare_compiler(archive, target, release, destination):
    raw = read_bounded(archive, MAX_ARCHIVE_BYTES)
    version = release["version"]
    require(sha256(raw) == release["archive_sha256"], f"{version}: archive checksum mismatch")
    stem = f"scarp-{version}-{target}"
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        binary = read_member(tar, f"{stem}/scarp", MAX_BINARY_BYTES)
        info = build_identity(read_member(tar, f"{stem}/BUILD-INFO.txt", 16 * 1024))
    require(sha256(binary) == release["binary_sha256"], f"{version}: executable checksum mismatch")
    wanted = {"version": version, "target": target, "commit": release["commit"], "working_tree": "clean"}
    require(all(info.get(k) == v for k, v in wanted.items()), f"{version}: archive build identity mismatch")
    destination.write_bytes(binary)
    destination.chmod(0o700)
    return info


def run_command(binary, arguments, cwd):
    try:
        result = subprocess.run(
            [binary, *arguments], cwd=cwd, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=TIMEOUT_SECONDS, check=False,
        )
    except subprocess.TimeoutExpired:
        return {"fault": "timeout"}
    if len(result.stdout) > MAX_OUTPUT_BYTES or len(result.stderr) > MAX_OUTPUT_BYTES:
        return {"fault": "output_limit"}
    # Preserve stdout/stderr exactly for UTF-8 fixtures, including final newline.
    try:
        return {"exit_code": result.returncode, "stdout": result.stdout.decode("utf-8"),
                "stderr": result.stderr.decode("utf-8")}
    except UnicodeDecodeError:
        return {"fault": "non_utf8_output"}


def normalized_result(result):
    if "fault" in result:
        return result.copy()
    return {
        "exit_code": result["exit_code"],
        "stdout_sha256": sha256(result["stdout"].encode("utf-8")),
        "stderr_sha256": sha256(result["stderr"].encode("utf-8")),
    }


def run_release(binary, release, fixtures, root, run=run_command):
    version = release["version"]
    version_result = run(binary, ["--version"], root)
    require(version_result == {"exit_code": 0, "stdout": f"scarp {version}\n", "stderr": ""},
            f"{version}: unexpected actual compiler version")
    verify_expected = {"exit_code": 0, "stdout": "", "stderr": ""}
    file = root / "case.srp"
    cases = []
    for task, label, source, expected in fixtures:
        file.write_bytes(source)
        verify = run(binary, ["verify", file.name], root)
        # Execute only a successful static fixture; distinguish checked failure
        # from a successful expected nonzero execution result.
        execute = (run(binary, ["exec", "--max-steps", str(MAX_STEPS), "--", file.name], root)
                   if verify == verify_expected else {"fault": "static_verification_failed"})
        passed = verify == verify_expected and execute == expected
        row = {
            "task": task, "id": label, "source_sha256": sha256(source),
            "expected": normalized_result(expected),
            "verify": normalized_result(verify), "execute": normalized_result(execute),
            "passed": passed,
        }
        if not passed:
            row["mismatch"] = {"verify": verify, "execute": execute}
        cases.append(row)
    return cases


def compatibility_report(root, archive_paths):
    manifest, manifest_sha = load_manifest(root)
    corpus = manifest["corpus"]
    fixtures = prepare_cases(root, corpus, manifest["releases"][0])
    require(len(archive_paths) == len(manifest["releases"]), "missing release archive")
    reports = []
    with tempfile.TemporaryDirectory(prefix="scarp-starter-compat-") as work:
        base = Path(work)
        binaries = []
        # Refuse corrupted participants before executing either compiler.
        for version_pin, archive in zip(manifest["releases"], archive_paths):
            sandbox = base / version_pin["version"]
            sandbox.mkdir()
            binary = sandbox / "scarp"
            build = prepare_compiler(archive, manifest["target"], version_pin, binary)
            binaries.append((version_pin, binary, build))
        for version_pin, binary, build in binaries:
            cases = run_release(binary, version_pin, fixtures, binary.parent)
            reports.append({
                "compiler": version_pin.copy(), "build_info": build,
                "passed_count": sum(row["passed"] for row in cases), "cases": cases,
            })
    return {
        "format": "scarp-starter-compatibility-report/v1",
        "scope": SCOPE,
        "manifest_sha256": manifest_sha,
        "corpus": corpus,
        "runner": {"target": TARGET, "max_steps": MAX_STEPS, "seconds_per_invocation": TIMEOUT_SECONDS},
        "case_count": len(fixtures),
        "passed": all(r["passed_count"] == len(fixtures) for r in reports),
        "releases": reports,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alpha1-archive", type=Path, required=True)
    parser.add_argument("--alpha2-archive", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = compatibility_report(ROOT, (args.alpha1_archive, args.alpha2_archive))
    except (ValueError, KeyError, TypeError, OSError, tarfile.TarError) as error:
        print(f"starter compatibility blocked: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
