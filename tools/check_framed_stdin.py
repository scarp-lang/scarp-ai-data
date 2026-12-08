"""Qualify a framed stdin workflow using Scarp alpha.1 and raw byte input."""

import argparse
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import subprocess
import tempfile

from individual_compiler import ARCHIVE_SHA256, ARCHIVE_URL, COMMIT, VERSION, prepare_compiler
from individual_record import no_duplicates


SOURCE = Path(__file__).resolve().parents[1] / "candidates/alpha1/framed-stdin/frame.srp"
MAIN = 'import "frame.srp" as frame;\n// इनपुट 🙂\nprint("session");\nframe.receipt();\n'
MODULE_PREFIX = "// Résumé 🌍\n"
PIN = {"version": VERSION, "commit": COMMIT, "archive_url": ARCHIVE_URL,
       "archive_sha256": ARCHIVE_SHA256}
EOF_CODE = "E0055"
ENCODING_CODE = "E0056"


@dataclass(frozen=True)
class Failure(Exception):
    code: str
    source_line: str
    site: str


class Stream:
    """Independent byte-based oracle: consume and decode only one selected line."""

    def __init__(self, wire):
        self.wire = wire
        self.offset = 0

    def read(self, source_line, site, fallback=None):
        if self.offset == len(self.wire):
            if fallback is not None:
                return fallback
            raise Failure(EOF_CODE, source_line, site)

        start = self.offset
        lf = self.wire.find(b"\n", start)
        if lf == -1:
            self.offset = len(self.wire)
            payload = self.wire[start:]
        else:
            self.offset = lf + 1
            payload = self.wire[start:lf]
            if payload.endswith(b"\r"):
                payload = payload[:-1]
        try:
            return payload.decode("utf-8", errors="strict")
        except UnicodeDecodeError as error:
            raise Failure(ENCODING_CODE, source_line, site) from error


@dataclass(frozen=True)
class Answer:
    out: bytes = b""
    err: bytes = b""
    failure: Failure | None = None


HEADER = ('bind mode =', 'read_line_or("stop")')
PROBE_ACTION = ('if mode == "probe"', 'read_line()')
PROBE_PAYLOAD = ('bind answer = read_line();', 'read_line()')
PAIR_FALLBACK = ('read_line_or(read_line())', 'read_line()')
PAIR_PRIMARY = ('read_line_or(read_line())', 'read_line_or(read_line())')
SINGLE = ('bind answer = read_line_or("default");', 'read_line_or("default")')


def receipt(wire):
    stream = Stream(wire)
    try:
        mode = stream.read(*HEADER, fallback="stop")
        heading = f"session\nmode {mode}\n"
        if mode in ("stop", ""):
            return Answer(heading.encode(), b"receipt\n")
        if mode == "probe" and stream.read(*PROBE_ACTION) == "go":
            value = stream.read(*PROBE_PAYLOAD)
        elif mode == "pair":
            fallback = stream.read(*PAIR_FALLBACK)
            value = stream.read(*PAIR_PRIMARY, fallback=fallback)
        elif mode == "single":
            value = stream.read(*SINGLE, fallback="default")
        else:
            return Answer((heading + "ignored\n").encode(), b"receipt\n")
        line = f"{mode} {len(value)} {len(value.encode())}\n"
        return Answer((heading + line + f"[{value}]\n").encode(), b"receipt\n")
    except Failure as error:
        return Answer(failure=error)


def good(out):
    return Answer(("session\n" + out).encode(), b"receipt\n")


def bad(code, location):
    return Answer(failure=Failure(code, *location))


AUTHORED = (
    ("eof-before-header", b"", good("mode stop\n")),
    ("empty-header-is-present", b"\r\n\xff\n", good("mode \n")),
    ("stop-leaves-invalid-surplus", b"stop\n\xff\n", good("mode stop\n")),
    ("non-probe-ignores-invalid-tail", b"ignore\n\xc0\xaf\n", good("mode ignore\nignored\n")),
    ("probe-declined-leaves-invalid-third-line", b"probe\r\nno\n\xff\n", good("mode probe\nignored\n")),
    ("probe-accepted-consumes-third-line", "probe\ngo\n雪🌍\r\n".encode(),
     good("mode probe\nprobe 2 7\n[雪🌍]\n")),
    ("probe-needs-status", b"probe\n", bad(EOF_CODE, PROBE_ACTION)),
    ("probe-needs-payload", b"probe\ngo\n", bad(EOF_CODE, PROBE_PAYLOAD)),
    ("probe-live-invalid-third-line", b"probe\ngo\n\xff", bad(ENCODING_CODE, PROBE_PAYLOAD)),
    ("single-eof", b"single", good("mode single\nsingle 7 7\n[default]\n")),
    ("single-empty-is-not-eof", b"single\n\n", good("mode single\nsingle 0 0\n[]\n")),
    ("single-preserves-unterminated-cr", b"single\nx\r", good("mode single\nsingle 2 2\n[x\r]\n")),
    ("single-preserves-nul-and-decomposed-text", "single\né\0\n".encode(),
     good("mode single\nsingle 3 4\n[é\0]\n")),
    ("pair-both-lines", "pair\r\nfirst\r\nनमस्ते 🌍 é\0\r\n".encode(),
     good("mode pair\npair 12 28\n[नमस्ते 🌍 é\0]\n")),
    ("pair-eager-fallback-used", b"pair\nfirst", good("mode pair\npair 5 5\n[first]\n")),
    ("pair-eager-fallback-required", b"pair\n", bad(EOF_CODE, PAIR_FALLBACK)),
    ("pair-invalid-fallback-fails-before-valid-primary", b"pair\n\xff\nvalid\n",
     bad(ENCODING_CODE, PAIR_FALLBACK)),
    ("pair-invalid-primary-is-not-eof", b"pair\nfirst\n\xff\n", bad(ENCODING_CODE, PAIR_PRIMARY)),
    ("header-invalid-even-with-valid-fallback", b"\xff\nsingle\n", bad(ENCODING_CODE, HEADER)),
)


def wire_matrix():
    valid = ("雪".encode(), "é🌍".encode(), b"\x00", b"a\rb")
    invalid = (b"\x80", b"\xc0\xaf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x9f")
    tails = (b"", b"\n", b"\r\n")
    prefixes = (
        b"stop\n", b"unknown\n", b"single\n", b"single\r\n",
        b"pair\n", b"pair\nbackup\r\n",
        b"probe\n", b"probe\ngo\n", b"probe\nnot-go\n",
    )
    explicit = {wire for _, wire, _ in AUTHORED}
    seen = set(explicit)
    for prefix, payload, tail in product(prefixes, (*valid, *invalid), tails):
        wire = prefix + payload + tail
        if wire not in seen:
            seen.add(wire)
            yield wire


def point(source, position):
    preceding = source[:position]
    return {"line": preceding.count("\n") + 1, "column": len(preceding.rsplit("\n", 1)[-1]) + 1}


def location(file, line_contains, selected):
    source = file.read_bytes().decode("utf-8")
    matches = []
    start = 0
    for line in source.splitlines(keepends=True):
        if line_contains in line:
            if line.count(selected) != 1:
                raise ValueError(f"ambiguous selector {selected!r}")
            matches.append(start + line.index(selected))
        start += len(line)
    if len(matches) != 1:
        raise ValueError(f"incorrect number of lines for {line_contains!r}")
    begin, = matches
    end = begin + len(selected)
    return {"path": str(file),
            "span": [len(source[:begin].encode()), len(source[:end].encode())],
            "start": point(source, begin), "end": point(source, end)}


def matches(root, answer, observation):
    if answer.failure is None:
        return (observation.returncode, observation.stdout, observation.stderr) == (0, answer.out, answer.err)
    if observation.returncode != 1 or observation.stdout:
        return False
    # JSON parsing also rejects leaked non-diagnostic output from eprint.
    diag = json.loads(observation.stderr, object_pairs_hook=no_duplicates)
    if (diag["code"], diag["schema_version"], diag["severity"], diag["span_encoding"],
            diag["column_encoding"], diag["position_base"]) != (
                answer.failure.code, 1, "error", "utf-8-bytes", "unicode-scalar", 1,
            ):
        return False
    primary = location(root / "frame.srp", answer.failure.source_line, answer.failure.site)
    caller = location(root / "main.srp", "frame.receipt()", "frame.receipt()")
    return (diag["primary"] == primary
            and [item["location"] for item in diag["related"]] == [caller])


def run(binary, entry, wire):
    return subprocess.run(
        [str(binary), "exec", "--max-steps", "100000", "--diagnostic-format=json", "--", str(entry)],
        cwd=entry.parent, input=wire, capture_output=True, timeout=10,
    )


def qualify(archive, root):
    binary = prepare_compiler(root, PIN, archive)
    entry = root / "main.srp"
    entry.write_bytes(MAIN.encode())
    (root / "frame.srp").write_bytes(MODULE_PREFIX.encode() + SOURCE.read_bytes())

    def check(label, wire, expected):
        result = run(binary, entry, wire)
        if not matches(root, expected, result):
            raise ValueError(f"{label}: {wire.hex()} -> {result!r}, expected {expected!r}")

    for label, wire, expected in AUTHORED:
        if receipt(wire) != expected:
            raise ValueError(f"authored outcome disagrees with byte oracle for {label}")
        check(label, wire, expected)
    matrix = tuple(wire_matrix())
    for index, wire in enumerate(matrix):
        check(f"matrix-{index}", wire, receipt(wire))
    return len(AUTHORED), len(matrix)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="scarp-framed-stdin-") as tmp:
        authored, matrix = qualify(args.compiler_archive, Path(tmp))
    print(f"{VERSION}: {authored} authored byte streams, {matrix} oracle streams on the Linux CLI")
    print("No interactive console, chunk-boundary, Docker, or promoted dataset claim.")


if __name__ == "__main__":
    main()
