"""Replay a validated review pack against an exact compiler executable."""
from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from .spec import (
    CompilerPin, EXECUTION_MODES, PackError, ReviewCase, ReviewPack, decode_json,
    digest, regular_or_directory, require,
)

MAX_PROCESS_BYTES = 64 * 1024
PROCESS_SECONDS = 8.0
BLOCK = 8192
FILE_SCHEME = re.compile(r"^\\\\\?\\")
REPLAY_KIND = "scarp-local-behavior-replay-v1"


@dataclass(frozen=True)
class ProcessReply:
    argv: tuple[str, ...]
    exit_code: int
    stdout: bytes
    stderr: bytes


@dataclass(frozen=True)
class CaseObservation:
    id: str
    family: str
    operation: str
    status: str
    exit_code: int
    version: str
    argv: tuple[str, ...]
    source_sha256: str
    metadata_sha256: str
    expected_sha256: str | None
    expected_stderr_sha256: str | None
    stdin_sha256: str | None
    stdout_sha256: str
    stderr_sha256: str
    stdout_bytes: int
    stderr_bytes: int
    diagnostic: dict | None

    def as_json(self) -> dict:
        return {
            "id": self.id,
            "family": self.family,
            "operation": self.operation,
            "status": self.status,
            "exit_code": self.exit_code,
            "version": self.version,
            "argv": list(self.argv),
            "source_sha256": self.source_sha256,
            "metadata_sha256": self.metadata_sha256,
            "expected_sha256": self.expected_sha256,
            "expected_stderr_sha256": self.expected_stderr_sha256,
            "stdin_sha256": self.stdin_sha256,
            "stdout_sha256": self.stdout_sha256,
            "stderr_sha256": self.stderr_sha256,
            "stdout_bytes": self.stdout_bytes,
            "stderr_bytes": self.stderr_bytes,
            "diagnostic": self.diagnostic,
        }


class ReplayError(PackError):
    """The exact source did not produce the declared, bounded result."""


def executable_digest(path: Path, expected_bytes: int) -> str:
    regular_or_directory(path)
    size = path.stat().st_size
    require(size == expected_bytes, "compiler: file length differs from the pinned executable")
    with path.open("rb") as stream:
        data = stream.read(expected_bytes + 1)
    require(len(data) == expected_bytes, "compiler: executable changed while reading")
    return digest(data)


def check_compiler(binary: Path, pin: CompilerPin, *, enforced_platform: bool = True) -> str:
    require(binary.is_absolute(), "compiler: pass an explicit absolute binary path")
    require(binary.suffix.lower() == ".exe", "compiler: the pinned Windows executable must end in .exe")
    if enforced_platform:
        require(platform.system() == "Windows" and platform.machine().upper() in {"AMD64", "X86_64"},
                "compiler: this release receipt runner expects Windows x64")
    actual = executable_digest(binary, pin.executable_bytes)
    require(actual == pin.executable_sha256, "compiler: executable SHA-256 differs")
    return actual


def test_env(scratch: Path) -> dict[str, str]:
    # The compiler doesn't use PATH to find other programs. Do not pass the
    # caller environment, proxy settings, tokens, personal HOME, or config.
    env = {"TEMP": str(scratch), "TMP": str(scratch), "LC_ALL": "C"}
    for name in ("SystemRoot", "WINDIR"):
        if name in os.environ:
            env[name] = os.environ[name]
    return env


class Capture:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.out = bytearray()
        self.err = bytearray()
        self.exceeded = threading.Event()
        self.error: OSError | None = None

    def read(self, stream, store: bytearray) -> None:
        try:
            while block := stream.read(BLOCK):
                with self.lock:
                    if len(self.out) + len(self.err) + len(block) > MAX_PROCESS_BYTES:
                        self.exceeded.set()
                        return
                    store.extend(block)
        except OSError as issue:
            with self.lock:
                self.error = issue
        finally:
            stream.close()


def invoke(binary: Path, argv: tuple[str, ...], project: Path) -> ProcessReply:
    """Capture exact stream bytes with a shared cap and no external shell."""
    capture = Capture()
    start = time.monotonic()
    try:
        child = subprocess.Popen(
            (str(binary), *argv),
            cwd=project,
            env=test_env(project),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            close_fds=True,
        )
    except OSError as issue:
        raise ReplayError("could not start the pinned interpreter") from issue
    assert child.stdout is not None and child.stderr is not None
    readers = (
        threading.Thread(target=capture.read, args=(child.stdout, capture.out), daemon=True),
        threading.Thread(target=capture.read, args=(child.stderr, capture.err), daemon=True),
    )
    for reader in readers:
        reader.start()
    timed_out = False
    try:
        while child.poll() is None:
            if capture.exceeded.is_set() or time.monotonic() - start > PROCESS_SECONDS:
                timed_out = not capture.exceeded.is_set()
                child.kill()
                break
            time.sleep(0.01)
        child.wait(timeout=1)
        for reader in readers:
            reader.join(timeout=1)
        if any(reader.is_alive() for reader in readers):
            raise ReplayError("compiler streams did not drain or close")
        if timed_out:
            raise ReplayError("pinned compiler exceeded bounded replay time")
        if capture.exceeded.is_set():
            raise ReplayError("pinned compiler exceeded bounded output capture")
        if capture.error:
            raise ReplayError("pinned compiler streams could not be read") from capture.error
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=1)
    return ProcessReply(argv, child.returncode, bytes(capture.out), bytes(capture.err))


@contextlib.contextmanager
def owned_scratch(base: Path) -> Iterator[Path]:
    require(base.is_absolute(), "scratch: pass an explicit absolute base directory")
    regular_or_directory(base, directory=True)
    own_base = base.resolve(strict=True)
    require(base.resolve(strict=True) == own_base, "scratch: base moved")
    folder = Path(tempfile.mkdtemp(prefix="scarp-behavior-", dir=own_base))
    try:
        yield folder
    finally:
        regular_or_directory(folder, directory=True)
        current = folder.resolve(strict=True)
        require(current.parent == own_base and current == folder and
                current.name.startswith("scarp-behavior-"), "scratch: refuse deletion outside exact owned directory")
        shutil.rmtree(current)


def _exact_entries(directory: Path, expected: set[str]) -> None:
    current = {item.name for item in directory.iterdir()}
    if current != expected:
        raise ReplayError("the pinned replay created or removed an unexpected scratch member")
    for found in directory.iterdir():
        regular_or_directory(found)


def _stage(directory: Path, case: ReviewCase) -> dict[str, str]:
    directory.mkdir()
    fixtures = {"case.srp": case.source}
    if case.stdin is not None:
        fixtures["case.stdin"] = case.stdin
    hashes = {}
    for name, data in fixtures.items():
        with (directory / name).open("xb") as stream:
            stream.write(data)
        hashes[name] = digest(data)
    return hashes


def _read_after(directory: Path, expected: dict[str, str]) -> None:
    _exact_entries(directory, set(expected))
    for name, sha in expected.items():
        with (directory / name).open("rb") as stream:
            data = stream.read(MAX_PROCESS_BYTES + 1)
        if len(data) > MAX_PROCESS_BYTES or digest(data) != sha:
            raise ReplayError("replay changed its source or input fixture")


def _argv(case: ReviewCase) -> tuple[str, ...]:
    if case.operation in {"static-pass", "static-diagnostic"}:
        return ("verify", "--diagnostic-format=json", "case.srp")
    if case.stdin is not None:
        return ("exec", "--input-file", "case.stdin", "case.srp")
    return ("exec", "case.srp")


def exact_version(binary: Path, scratch: Path, expected: str) -> None:
    probe = invoke(binary, ("version",), scratch)
    require(probe.exit_code == 0 and not probe.stderr and
            probe.stdout.strip() == f"scarp {expected}".encode(), "compiler: version output does not match pin")


def _report_row(reply: ProcessReply) -> dict:
    channels = [raw for raw in (reply.stdout, reply.stderr) if raw.strip()]
    if len(channels) != 1:
        raise ReplayError("expected a single structured diagnostic channel")
    payload = decode_json(channels[0], "structured compiler diagnostic")
    if type(payload) is not dict:
        raise ReplayError("compiler diagnostic is not a JSON object")
    return payload


def _source_matches(path: object, scratch: Path) -> bool:
    if type(path) is not str or len(path) > 1024:
        return False
    clean = FILE_SCHEME.sub("", path)
    if clean in ("case.srp", "./case.srp", r".\case.srp"):
        return True
    normalized = os.path.normcase(os.path.normpath(clean))
    exact = os.path.normcase(os.path.normpath(str(scratch / "case.srp")))
    return normalized == exact


def _positive_position(raw: object, location: str) -> tuple[int, int]:
    if not isinstance(raw, dict) or type(raw.get("line")) is not int or type(raw.get("column")) is not int:
        raise ReplayError(f"diagnostic {location} lacks integer coordinates")
    line, column = raw["line"], raw["column"]
    if not (1 <= line <= 400 and 1 <= column <= 25000):
        raise ReplayError(f"diagnostic {location} is outside the bounded source")
    return line, column


def _offset_to_position(source: bytes, offset: int) -> tuple[int, int]:
    if not 0 <= offset <= len(source):
        raise ReplayError("diagnostic byte offset falls outside fixture")
    try:
        prefix = source[:offset].decode("utf-8")
    except UnicodeDecodeError as error:
        raise ReplayError("diagnostic byte offset splits a UTF-8 code point") from error
    parts = prefix.split("\n")
    return len(parts), len(parts[-1]) + 1


def _verify_diagnostic(reply: ProcessReply, case: ReviewCase, stage: Path) -> dict:
    if reply.exit_code != 1 or case.diagnostic is None:
        raise ReplayError("expected an unsuccessful static verification exit")
    obj = _report_row(reply)
    if (obj.get("schema_version"), obj.get("severity"), obj.get("code"),
            obj.get("span_encoding"), obj.get("column_encoding"), obj.get("position_base")) != (
        1, "error", case.diagnostic.code, "utf-8-bytes", "unicode-scalar", 1,
    ):
        raise ReplayError("diagnostic code, severity or coordinate contract differs")
    msg = obj.get("message")
    if type(msg) is not str or not msg:
        raise ReplayError("diagnostic message was missing")
    if any(fragment not in msg for fragment in case.diagnostic.related):
        raise ReplayError("diagnostic did not contain the declared message excerpts")
    origin = obj.get("primary")
    if type(origin) is not dict or not _source_matches(origin.get("path"), stage):
        raise ReplayError("diagnostic points to an unexpected fixture")
    start, end = _positive_position(origin.get("start"), "start"), _positive_position(origin.get("end"), "end")
    if start[0] != case.diagnostic.line or end < start:
        raise ReplayError("diagnostic line or endpoint order differs")
    span = origin.get("span")
    if type(span) is not list or len(span) != 2 or any(type(x) is not int for x in span) or span[1] < span[0]:
        raise ReplayError("diagnostic missing exact byte interval")
    if _offset_to_position(case.source, span[0]) != start or _offset_to_position(case.source, span[1]) != end:
        raise ReplayError("byte span and source position disagree")
    # Do not export local diagnostic stdout, absolute paths, or snippets.
    return {"code": obj["code"], "severity": "error", "file": "case.srp",
            "start": list(start), "end": list(end), "span": span, "message_sha256": digest(msg.encode())}


def _check_reply(reply: ProcessReply, case: ReviewCase, stage: Path) -> dict | None:
    if case.operation == "static-diagnostic":
        return _verify_diagnostic(reply, case, stage)
    if reply.exit_code != 0:
        raise ReplayError("successful case unexpectedly returned a nonzero code")
    if case.operation in EXECUTION_MODES and case.expected is None:
        raise ReplayError("broken interpreter case: missing expected stdout")
    if case.operation == "execute-streams" and not case.expected_stderr:
        raise ReplayError("broken stream case: missing expected stderr")
    for stream, actual, expected in (
        ("stdout", reply.stdout, case.expected or b""),
        ("stderr", reply.stderr, case.expected_stderr or b""),
    ):
        if actual != expected:
            first = next((offset for offset, pair in enumerate(zip(actual, expected))
                          if pair[0] != pair[1]), min(len(actual), len(expected)))
            raise ReplayError(
                f"{stream} differs at UTF-8 byte {first} (actual {len(actual)}, expected {len(expected)})"
            )
    return None


def observe(binary: Path, stage: Path, case: ReviewCase, pin: CompilerPin) -> CaseObservation:
    expected_files = _stage(stage, case)
    reply = invoke(binary, _argv(case), stage)
    _read_after(stage, expected_files)
    diagnostic = _check_reply(reply, case, stage)
    return CaseObservation(
        case.id, case.family, case.operation, "verified_exact", reply.exit_code, pin.version, reply.argv,
        case.source_hash, case.metadata_hash, case.fixture_hash, case.stderr_fixture_hash, case.stdin_hash,
        digest(reply.stdout), digest(reply.stderr), len(reply.stdout), len(reply.stderr), diagnostic,
    )


def take_pack_receipt(
    pack: ReviewPack,
    binary: Path,
    scratch_base: Path,
    only: set[str] | None = None,
) -> dict:
    wanted = {row.id for row in pack.cases} if only is None else set(only)
    require(bool(wanted) and wanted <= {case.id for case in pack.cases}, "replay: unknown or empty subset")
    compiler_hash = check_compiler(binary, pack.pin)
    rows = []
    failed = []
    with owned_scratch(scratch_base) as scratch:
        exact_version(binary, scratch, pack.pin.version)
        _exact_entries(scratch, set())
        for case in pack.cases:
            if case.id not in wanted:
                continue
            try:
                received = observe(binary, scratch / case.id, case, pack.pin)
            except (ReplayError, PackError) as error:
                failed.append({"id": case.id, "type": "replay-disagreement", "message": str(error)})
            else:
                rows.append(received.as_json())
        if check_compiler(binary, pack.pin) != compiler_hash:
            raise ReplayError("compiler identity changed during replay")
    return {
        "schema": REPLAY_KIND,
        "pack_id": pack.id,
        "compiler": pack.pin.version,
        "compiler_commit": pack.pin.commit,
        "compiler_executable_sha256": compiler_hash,
        "pack_manifest_sha256": pack.manifest_hash,
        "scope": "complete-pack" if len(wanted) == len(pack.cases) else "selected-only",
        "status": "failed" if failed else "verified_exact",
        "verified": len(rows),
        "requested": len(wanted),
        "rows": rows,
        "failures": failed,
        "data_license_review": "pending",
        "train_export_authorized": False,
        "distribution_authorized": False,
        "public_regression_is_not_blind": True,
    }


def normalized_json(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
