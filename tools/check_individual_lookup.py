"""Reproduce and qualify the first individual Scarp task.

Structural checks are not compiler evidence. --live downloads the pinned
official archive and executes every case in isolated Docker containers.
"""
import argparse
import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/individual/0.0.8-alpha.1/safe-list-index.json"
MAX_ARCHIVE = 32 * 1024 * 1024
MIN, MAX = -(2**63), 2**63 - 1


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value):
    require(isinstance(value, str) and re.fullmatch(r"-?(0|[1-9][0-9]*)", value) is not None, "noncanonical integer")
    n = int(value)
    require(str(n) == value and MIN <= n <= MAX, "integer outside signed 64-bit range")
    return n


def expected_output(xs, index):
    # Independent enumeration oracle; deliberately no Python negative indexing.
    for pos, item in enumerate(xs):
        if pos == index:
            return f"some {item}\n"
    return "none\n"


def harness(xs, index):
    literal = "[list: " + (", ".join(map(str, xs)) if xs else "<integer>") + "]"
    return (f"bind original = {literal};\n"
            f"bind answer: option<integer> = safe_at(original, {index});\n"
            f"assert(original == {literal});\n"
            'match on answer { case Some(v) { print("some", v); } case None { print("none"); } }\n')


def no_duplicates(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, f"duplicate JSON key: {key}")
        value[key] = item
    return value


def check(data):
    require(data["format"] == "scarp-individual-task/v1", "wrong format")
    require(data["id"] == "scarp-task-safe-list-index", "wrong task")
    require(data["validation"] == {"status": "pending"}, "unreviewed evidence")
    require(data["license_status"] == "pending_review", "licensing gate")
    require(data["intended_use"] == "curated_training_candidate", "wrong split")
    pin = data["compiler"]
    require(pin["version"] == "0.0.8-alpha.1", "wrong version")
    require(pin["commit"] == "1fb543716cdac3ecf99d271a071c3129cfc6ab86", "wrong source commit")
    require(pin["archive_sha256"] == "9d13fa9c2393d477d8d0dc6093ef9ecc6255402f74486a201ebf3b87f3b16661", "wrong archive digest")
    require(pin["archive_url"] == "https://github.com/scarp-lang/scarp/releases/download/v0.0.8-alpha.1/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz", "wrong archive URL")
    require(data["signature"] == "pure funcra safe_at(xs: list<integer>, index: integer) -> option<integer>", "signature")
    require(data["reference"] == data["signature"] + " {\n    return list_get(xs, index);\n}\n", "reference")
    ids, arguments = set(), set()
    outputs = {}
    decoded = {}
    for case in data["cases"]:
        label = case["id"]
        require(re.fullmatch(r"[a-z][a-z0-9_]*", label) is not None and label not in ids, "invalid or duplicate case id")
        ids.add(label)
        args = case["arguments"]
        require(set(args) == {"xs", "index"} and isinstance(args["xs"], list) and len(args["xs"]) <= 64, "invalid arguments")
        xs, i = [integer(x) for x in args["xs"]], integer(args["index"])
        key = (tuple(xs), i)
        require(key not in arguments, "duplicate arguments")
        arguments.add(key)
        expected = {"exit_code": 0, "stdout": expected_output(xs, i), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == expected, f"{label}: oracle mismatch")
        require(case["harness"] == harness(xs, i), f"{label}: harness mismatch")
        outputs[label], decoded[label] = expected["stdout"], key
    required = {
        "empty_zero": "none\n", "empty_negative": "none\n", "empty_max": "none\n",
        "single_zero": "some 0\n", "single_negative": "some -9\n", "single_past": "none\n",
        "first": "some 17\n", "interior_zero": "some 0\n", "interior_negative": "some -8\n",
        "last_duplicate": "some 17\n", "past_end": "none\n", "negative_one": "none\n",
        "minimum_index": "none\n", "maximum_index": "none\n",
        "minimum_payload": "some -9223372036854775808\n", "maximum_payload": "some 9223372036854775807\n",
        "long_first": "some -70\n", "long_last": "some 119\n", "long_past": "none\n",
        "shifted": "some -8\n", "appended": "some 66\n",
    }
    require(outputs == required, "explicit boundary expectation mismatch")
    require(decoded["minimum_index"][1] == MIN and decoded["maximum_index"][1] == MAX, "index extrema missing")
    require(decoded["minimum_payload"][0][0] == MIN and decoded["maximum_payload"][0][1] == MAX, "payload extrema missing")
    require(len(decoded["long_last"][0]) == 64 and decoded["long_last"][1] == 63 and decoded["long_past"][1] == 64, "length boundary missing")
    old, i = decoded["interior_negative"]
    new, j = decoded["shifted"]
    require(new[1:] == old and j == i + 1 and outputs["shifted"] == outputs["interior_negative"], "prepend relation")
    old, i = decoded["past_end"]
    new, j = decoded["appended"]
    require(new[:-1] == old and i == j == len(old), "append relation")
    return len(ids)


def live(data):
    pin = data["compiler"]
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
        results = []
        for case in data["cases"]:
            actual = execute(args, data["reference"] + "\n" + case["harness"])
            results.append({"id": case["id"], "expected": case["expected"], "actual": actual, "passed": actual == case["expected"]})
        report = {"task": data["id"], "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
                  "compiler": pin, "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                  "image": image, "version_output": version, "results": results}
        out = ROOT / "reports" / "individual-safe-list-index.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        require(all(r["passed"] for r in results), "one or more compiler cases failed")
        print(f"{len(results)}/{len(results)} live compiler cases passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    data = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    count = check(data)
    print(f"{count} candidate cases passed structural and independent oracle checks")
    if args.live:
        live(data)
