"""Load the official Scarp compiler for individual dataset qualification."""
import hashlib
import tarfile
import urllib.request
from pathlib import Path

VERSION = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
ARCHIVE_ROOT = f"scarp-{VERSION}-x86_64-unknown-linux-gnu"
ARCHIVE_URL = f"https://github.com/scarp-lang/scarp/releases/download/v{VERSION}/{ARCHIVE_ROOT}.tar.gz"
ARCHIVE_SHA256 = "9d13fa9c2393d477d8d0dc6093ef9ecc6255402f74486a201ebf3b87f3b16661"
BINARY_SHA256 = "eba9810c7a54d2f9517f8eb1c24e3b11021ae9883b9b00a02c7c70990a1debb6"
MAX_ARTIFACT_BYTES = 32 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_pin(pin):
    for key, value in (("version", VERSION), ("commit", COMMIT),
                       ("archive_sha256", ARCHIVE_SHA256), ("archive_url", ARCHIVE_URL)):
        require(pin.get(key) == value, f"wrong compiler {key}")


def copy_verified(src, dest, sha256, label, expected_size=None, limit=MAX_ARTIFACT_BYTES):
    """Verify the same bytes written to a new private path; keep no bad output."""
    digest = hashlib.sha256()
    size = 0
    with dest.open("xb") as out:
        try:
            while block := src.read(65536):
                size += len(block)
                require(size <= limit, f"{label} too large")
                digest.update(block)
                out.write(block)
            require(size > 0 and (expected_size is None or size == expected_size),
                    f"{label} size mismatch")
            require(digest.hexdigest() == sha256, f"{label} hash mismatch")
        except BaseException:
            out.close()
            dest.unlink()
            raise


def extract_binary(archive, output):
    with tarfile.open(archive, "r:gz") as tar:
        members = [entry for entry in tar if entry.name == ARCHIVE_ROOT + "/scarp"]
        require(len(members) == 1 and members[0].isfile(), "unexpected executable inventory")
        member, = members
        require(0 < member.size <= MAX_ARTIFACT_BYTES, "unexpected executable size")
        with tar.extractfile(member) as src:
            copy_verified(src, output, BINARY_SHA256, "executable", member.size)
    output.chmod(0o755)


def prepare_compiler(root: Path, pin, local_archive: Path | None = None):
    check_pin(pin)
    archive, program = root / "scarp.tar.gz", root / "scarp"
    stream = (local_archive.open("rb") if local_archive is not None
              else urllib.request.urlopen(ARCHIVE_URL, timeout=30))
    with stream as src:
        # Copy local input too; extraction cannot race with a replaced local file.
        copy_verified(src, archive, ARCHIVE_SHA256, "archive")
    extract_binary(archive, program)
    return program
