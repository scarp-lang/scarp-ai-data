"""Compare static verify, silent evaluating check and replaying exec on alpha.1."""

import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import subprocess
import tempfile

from check_inventory_and_tail import PIN, check_location, expected_location, failure_payload
from individual_compiler import VERSION, prepare_compiler

FAMILY = Path(__file__).resolve().parents[1] / "candidates/alpha1/phase-gates"
MODES = ("verify", "check", "exec")
PREFIX = (
    'import "stages.srp" as stage;\n// phase 🌱 सीमा\n'
    'print("ahead");\neprint("aside");\n'
)


@dataclass(frozen=True)
class Probe:
    name: str
    operation: str
    enabled: bool
    argument: int = 0
    stdin: bytes = b""
    max_prints: int | None = None

    def call(self):
        state = str(self.enabled).lower()
        if self.operation == "ratio":
            return f"stage.ratio({state}, {self.argument})"
        if self.operation == "lookup":
            return f"stage.lookup({state}, {self.argument})"
        if self.operation == "selected_input":
            return f"stage.selected_input({state})"
        if self.operation == "fixed":
            return "stage.healthy()"
        raise ValueError(f"unsupported probe: {self.operation}")

    def source(self):
        prefix = PREFIX
        if self.operation == "fixed":
            prefix = prefix.replace("stages.srp", "unused_type_error.srp")
        return prefix + f"print({self.call()});\n"


@dataclass(frozen=True)
class Failure:
    code: str
    module: str
    marker: str
    start_after: str = ""


BAD_RETURN = Failure("E0021", "unused_type_error.srp", "return true;")
CONTRACT = Failure("E0026", "stages.srp", "needs allowed;")
DIVISION = Failure("E0008", "stages.srp", "/", "return 24")
OFFSET = Failure("E0063", "stages.srp", "offset", "shelves[")
NO_READER = Failure("E0054", "stages.srp", "read_line()", "return read_line")
BAD_INPUT = Failure("E0056", "stages.srp", "read_line()", "return read_line")
PRINT_BUDGET = (
    Failure("E0018", "entry.srp", 'print("ahead");'),
    Failure("E0018", "entry.srp", 'eprint("aside");'),
)


def truncating_ratio(numerator, divisor):
    return (abs(numerator) // abs(divisor)) * (-1 if (numerator < 0) != (divisor < 0) else 1)


def expected(probe, mode):
    if probe.operation == "fixed":
        return BAD_RETURN
    if mode == "verify":
        return b"", b""
    # All three output calls are admitted before evaluating their arguments.
    if probe.max_prints is not None and probe.max_prints < 2:
        return PRINT_BUDGET[probe.max_prints]
    if probe.max_prints == 2:
        return Failure("E0018", "entry.srp", f"print({probe.call()});")
    if probe.operation == "ratio":
        if not probe.enabled:
            return CONTRACT
        if probe.argument == 0:
            return DIVISION
        answer = str(truncating_ratio(24, probe.argument)).encode()
    elif probe.operation == "lookup":
        offset = probe.argument
        if probe.enabled and not 0 <= offset <= 2:
            return OFFSET
        answer = str((2, 5, 11)[offset] if probe.enabled else -9).encode()
    elif probe.operation == "selected_input":
        if not probe.enabled:
            answer = b"not selected"
        elif mode == "check":
            return NO_READER
        else:
            first, delimiter, _ = probe.stdin.partition(b"\n")
            if delimiter and first.endswith(b"\r"):
                first = first[:-1]
            try:
                first.decode("utf-8")
            except UnicodeDecodeError:
                return BAD_INPUT
            answer = first
    else:
        raise ValueError(f"unsupported probe: {probe.operation}")
    if mode == "check":
        return b"", b""
    return b"ahead\n" + answer + b"\n", b"aside\n"


AUTHORED = (
    (Probe("contract-before-division", "ratio", False, 0), CONTRACT, CONTRACT),
    (Probe("negative-truncation", "ratio", True, -7), (b"", b""), (b"ahead\n-3\n", b"aside\n")),
    (Probe("print-preflight-before-division", "ratio", True, 0, max_prints=2),
     Failure("E0018", "entry.srp", "print(stage.ratio(true, 0));"),
     Failure("E0018", "entry.srp", "print(stage.ratio(true, 0));")),
    (Probe("prior-output-limit-before-array-index", "lookup", True, 99, max_prints=1),
     PRINT_BUDGET[1], PRINT_BUDGET[1]),
    (Probe("unevaluated-array-access", "lookup", False, -1),
     (b"", b""), (b"ahead\n-9\n", b"aside\n")),
    (Probe("selected-input-needs-explicit-reader", "selected_input", True, stdin="hé界\r\nextra".encode()),
     NO_READER, ("ahead\nhé界\n".encode(), b"aside\n")),
    (Probe("selected-malformed-input", "selected_input", True, stdin=b"\xf0\x9f\n"),
     NO_READER, BAD_INPUT),
    (Probe("unselected-malformed-input", "selected_input", False, stdin=b"\xff\n"),
     (b"", b""), (b"ahead\nnot selected\n", b"aside\n")),
    (Probe("unused-imported-function-still-typed", "fixed", False, max_prints=0),
     BAD_RETURN, BAD_RETURN),
)


def matrix():
    for i, (operation, enabled, value, prints) in enumerate(product(
        ("ratio", "lookup"), (True, False), (-3, -1, 0, 2, 3), (None, 0, 1, 2, 3),
    )):
        yield Probe(f"numeric-{i:03}", operation, enabled, value, max_prints=prints)
    for i, (selected, raw, prints) in enumerate(product(
        (True, False), (b"\n", b"bare\r", b"\x00\n", "🌱\r\n".encode(), b"\xff\n"), (0, 2, 3),
    )):
        yield Probe(f"input-{i:03}", "selected_input", selected, stdin=raw, max_prints=prints)


def check_probe(probe, mode, process, sources):
    oracle = expected(probe, mode)
    if not isinstance(oracle, Failure):
        if (process.returncode, process.stdout, process.stderr) != (0, *oracle):
            raise ValueError(f"{probe.name}/{mode}: actual {process!r}; expected {oracle!r}")
        return
    diag = failure_payload(f"{probe.name}/{mode}", process, oracle.code)
    text = sources[oracle.module]
    start = text.index(oracle.start_after) if oracle.start_after else 0
    check_location(diag["primary"], oracle.module, expected_location(text, oracle.marker, start))
    related = tuple(item["location"] for item in diag["related"])
    if oracle is BAD_RETURN:
        expected_related = (
            expected_location(text, "dormant"),
            expected_location(text, "true"),
        )
        if len(related) != len(expected_related):
            raise ValueError("static return rejection lost related declaration/expression")
        for loc, target in zip(related, expected_related, strict=True):
            check_location(loc, oracle.module, target)
    elif oracle.module != "entry.srp":
        if len(related) != 1:
            raise ValueError("runtime rejection lost related caller")
        check_location(related[0], "entry.srp", expected_location(sources["entry.srp"], probe.call()))
    elif related:
        raise ValueError("an entry-level output error has no related call sites")


def qualify(binary, work, probe, sources):
    sources = {**sources, "entry.srp": probe.source()}
    (work / "entry.srp").write_bytes(sources["entry.srp"].encode())
    for mode in MODES:
        budget = []
        if mode != "verify" and probe.max_prints is not None:
            budget = ["--max-prints", str(probe.max_prints)]
        process = subprocess.run(
            [binary, mode, "--diagnostic-format=json", *budget, "--", "entry.srp"],
            input=probe.stdin,
            capture_output=True,
            cwd=work,
            timeout=8,
            check=False,
        )
        check_probe(probe, mode, process, sources)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args(argv)
    probes = tuple(matrix())
    with tempfile.TemporaryDirectory(prefix="scarp-phase-gates-") as folder:
        work = Path(folder)
        compiler = prepare_compiler(work, PIN, args.compiler_archive)
        sources = {}
        for name in ("stages.srp", "unused_type_error.srp"):
            sources[name] = "// पूर्वस्थित 🌱\n" + (FAMILY / name).read_text(encoding="utf-8")
            (work / name).write_bytes(sources[name].encode("utf-8"))
        for probe, check, run in AUTHORED:
            verify = BAD_RETURN if probe.operation == "fixed" else (b"", b"")
            if tuple(expected(probe, mode) for mode in MODES) != (verify, check, run):
                raise ValueError(f"{probe.name}: authored and oracle results disagree")
            qualify(compiler, work, probe, sources)
        for probe in probes:
            qualify(compiler, work, probe, sources)
    print(f"{VERSION}: {len(AUTHORED)} authored and {len(probes)} matrix cases over {len(MODES)} modes; "
          f"{(len(AUTHORED) + len(probes)) * len(MODES)} direct CLI runs")
    print("Linux release evidence only; not a candidate promotion.")


if __name__ == "__main__":
    main()
