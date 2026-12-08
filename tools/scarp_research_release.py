"""Offline release identity and execution shared by standalone research checks."""
import hashlib
import io
import json
import subprocess
import tarfile

I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1
MAX_ARCHIVE = 32 * 1024 * 1024
VERSION = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
PACKAGE = f"scarp-{VERSION}-x86_64-unknown-linux-gnu"
PIN = {
    "version": VERSION,
    "commit": COMMIT,
    "archive_url": f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{PACKAGE}.tar.gz",
    "archive_sha256": "9d13fa9c2393d477d8d0dc6093ef9ecc6255402f74486a201ebf3b87f3b16661",
}
def require(condition, detail):
    if not condition:
        raise ValueError(detail)

def unique_object(items):
    result = {}
    for key, value in items:
        require(key not in result, f"duplicate object key {key}")
        result[key] = value
    return result

def parse_json(text):
    return json.loads(text, object_pairs_hook=unique_object)

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def read_small(path, limit=65536):
    # Limit the actual bytes, not just a stat observed before opening.
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, f"file exceeds byte limit: {path.name}")
    return data

def i64(value):
    return type(value) is int and I64_MIN <= value <= I64_MAX

def parse_build_info(data):
    rows = [line.split("=", 1) for line in data.decode("utf-8").splitlines() if line]
    info = unique_object(rows)
    require(info.get("version") == VERSION and info.get("commit") == COMMIT
            and info.get("target") == "x86_64-unknown-linux-gnu"
            and info.get("working_tree") == "clean", "build-info/source identity mismatch")
    return info

def extract_compiler(archive, directory):
    archive_bytes = read_small(archive, MAX_ARCHIVE)
    require(sha256(archive_bytes) == PIN["archive_sha256"], "release archive SHA-256 mismatch")
    expected_members = {f"{PACKAGE}/scarp", f"{PACKAGE}/BUILD-INFO.txt"}
    payload = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as package:
        for member in package:
            if member.name not in expected_members:
                continue
            require(member.name not in payload and member.isfile()
                    and 0 < member.size <= MAX_ARCHIVE, "release member inventory mismatch")
            reader = package.extractfile(member)
            require(reader is not None, "release member is unreadable")
            with reader:
                payload[member.name] = reader.read(member.size + 1)
            require(len(payload[member.name]) == member.size, "release member length mismatch")
    require(set(payload) == expected_members, "release member missing")
    info = parse_build_info(payload[f"{PACKAGE}/BUILD-INFO.txt"])
    content = payload[f"{PACKAGE}/scarp"]
    binary = directory / "scarp"
    binary.write_bytes(content)
    binary.chmod(0o700)
    return binary, {"build_info": info, "binary_sha256": sha256(content)}

def run_command(binary, args, directory):
    result = subprocess.run([str(binary), *args], cwd=directory,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
    require(len(result.stdout) <= 65536 and len(result.stderr) <= 65536, "bounded output exceeded")
    return result
