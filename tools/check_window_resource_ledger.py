"""Verify nested numerical windows and cumulative materializations on pinned alpha.1."""
import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import subprocess
import tempfile

from individual_compiler import ARCHIVE_SHA256, ARCHIVE_URL, COMMIT, VERSION, prepare_compiler
from individual_record import decode_json

SOURCE = Path(__file__).resolve().parents[1] / "candidates/alpha1/window-quota/window_ledger.srp"
PIN = {"version": VERSION, "commit": COMMIT, "archive_url": ARCHIVE_URL,
       "archive_sha256": ARCHIVE_SHA256}

FLOATS = (-5.0, 1.0, 9.0, -3.0)
INTEGERS = (7, -11, 0)
OUTER = 'print("prior 🌾");\neprint("prior प्रमाण");\n'


@dataclass(frozen=True)
class Operation:
    bank: str
    offset: int
    count: int

    def call(self):
        name = "stitch_visible" if self.bank == "finite" else "convert_visible"
        return f"{name}({self.bank}, {self.offset}, {self.count})"


@dataclass(frozen=True)
class Case:
    name: str
    operations: tuple[Operation, ...]
    cap: int


@dataclass(frozen=True)
class Outcome:
    stdout: str = ""
    code: str | None = None
    site: str | None = None
    call_index: int | None = None


def literals():
    return {
        "finite": "[" + ", ".join(map(str, FLOATS)) + "]",
        "signed": "[integer: " + ", ".join(map(str, INTEGERS)) + "]",
    }


def requested_banks(case):
    return tuple(dict.fromkeys(op.bank for op in case.operations))


def vector_text(values):
    return "[" + ", ".join(str(float(value)) for value in values) + "]"


def render(case, reference):
    """Return exact source plus each call's character offset, even for repeats."""
    lines = [reference, "\n// view accounting: Δ पाठ 🌾\n", OUTER]
    for bank in requested_banks(case):
        lines.append(f"bind {bank} = {literals()[bank]};\n")
    start = sum(map(len, lines))
    call_spans = []
    for operation in case.operations:
        call = operation.call()
        prefix = "{ print("
        call_spans.append((start + len(prefix), len(call)))
        line = prefix + call + "); }\n"
        lines.append(line)
        start += len(line)
    return "".join(lines), call_spans


def predict(case):
    """Independent event ledger: cost only for numerical buffers, not views."""
    banks = {"finite": FLOATS, "signed": INTEGERS}
    used = 0
    streams = ["prior 🌾\n"]
    for bank in requested_banks(case):
        used += len(banks[bank]) * 8
        if used > case.cap:
            return Outcome(code="E0036", site=literals()[bank])

    for index, op in enumerate(case.operations):
        data = banks[op.bank]
        call_site = ("window(values, offset, count)" if op.bank == "finite" else "offset")
        if op.offset < 0:
            return Outcome(code="E0033", site=call_site, call_index=index)
        if op.count < 0:
            site = call_site if op.bank == "finite" else "count"
            return Outcome(code="E0032", site=site, call_index=index)
        if op.offset + op.count > len(data):
            return Outcome(code="E0033", site=call_site, call_index=index)
        saved = tuple(data[op.offset:op.offset + op.count])
        if op.bank == "finite":
            result = saved + data
            marker = "0"
            site = "stitch(visible, values)"
        else:
            result = saved
            marker = str(len(saved))
            site = "ints_to_vector(selected)"
        used += 8 * len(result)
        if used > case.cap:
            return Outcome(code="E0036", site=site, call_index=index)
        streams.extend((marker + "\n", vector_text(result) + "\n"))
    return Outcome(stdout="".join(streams))


def cases():
    f = lambda offset, count: Operation("finite", offset, count)
    s = lambda offset, count: Operation("signed", offset, count)
    handwritten = (
        Case("scope-does-not-refund", (f(1, 2), f(4, 0)), 111),
        Case("exact-boundary", (f(1, 2), f(4, 0)), 112),
        Case("empty-signed-conversion-free", (s(3, 0), s(3, 0)), 24),
        Case("one-budget-across-banks", (f(2, 1), s(0, 1)), 103),
        Case("geometry-before-materialization", (f(4, 1),), 32),
        Case("literal-before-call", (f(4, 1),), 31),
    )
    matrix = []
    for bank, offsets, counts, caps in (
        ("finite", (-1, 0, 1, 4, 5), (-1, 0, 1, 4), (31, 32, 63, 64, 71, 72, 95, 96)),
        ("signed", (-1, 0, 1, 3, 4), (-1, 0, 1, 3), (23, 24, 31, 32, 47, 48)),
    ):
        for index, (offset, count, cap) in enumerate(product(offsets, counts, caps)):
            matrix.append(Case(f"{bank}-{index}", (Operation(bank, offset, count),), cap))
    for index, (left, right, cap) in enumerate(product(
        (f(1, 2), f(4, 0), s(1, 2), s(3, 0)),
        (f(0, 3), f(4, 0), s(1, 2), s(3, 0)),
        (23, 31, 55, 56, 71, 72, 79, 80, 103, 104, 119, 120, 139, 140),
    )):
        matrix.append(Case(f"two-scopes-{index}", (left, right), cap))
    return handwritten, tuple(matrix)


def location(source, path, start, width):
    def position(offset):
        prefix = source[:offset]
        return {"line": prefix.count("\n") + 1, "column": len(prefix.rsplit("\n", 1)[-1]) + 1}

    end = start + width
    return {"path": str(path), "span": [len(source[:start].encode()), len(source[:end].encode())],
            "start": position(start), "end": position(end)}


def source_site(source, operation, site):
    if site in literals().values():
        return source.index(site)
    if operation.bank == "signed" and site in ("offset", "count"):
        start = source.index("ints_window(entries, offset, count)")
        return source.index(site, start)
    return source.index(site)


def check_outcome(process, source, path, call_spans, case, expected):
    if expected.code is None:
        if (process.returncode, process.stdout.decode(), process.stderr.decode()) != (
            0, expected.stdout, "prior प्रमाण\n",
        ):
            raise AssertionError(f"{case.name}: unexpected successful-stream outcome {process}")
        return
    if (process.returncode, process.stdout) != (1, b""):
        raise AssertionError(f"{case.name}: expected a diagnostic and atomic stdout")
    diagnostic = decode_json(process.stderr)
    if diagnostic["code"] != expected.code or diagnostic["schema_version"] != 1:
        raise AssertionError(f"{case.name}: unexpected diagnostic {diagnostic}")
    operation = None if expected.call_index is None else case.operations[expected.call_index]
    offset = source_site(source, operation, expected.site)
    if diagnostic["primary"] != location(source, path, offset, len(expected.site)):
        raise AssertionError(f"{case.name}: incorrect diagnostic primary {diagnostic}")
    expected_related = []
    if operation is not None:
        offset, width = call_spans[expected.call_index]
        name = operation.call().split("(", 1)[0]
        expected_related.append({"message": f"called funcra {name} here",
                                 "location": location(source, path, offset, width)})
    if diagnostic["related"] != expected_related:
        raise AssertionError(f"{case.name}: incorrect call-site context {diagnostic}")
    if expected.code == "E0036" and diagnostic["message"] != (
        f"cumulative vector allocation limit of {case.cap} bytes exceeded"
    ):
        raise AssertionError(f"{case.name}: allocation error reports wrong cap {diagnostic}")


def verify(binary, workspace):
    reference = SOURCE.read_text(encoding="utf-8")
    handwritten, matrix = cases()
    for number, case in enumerate((*handwritten, *matrix)):
        path = workspace / f"case-{number}.srp"
        source, call_spans = render(case, reference)
        path.write_text(source, encoding="utf-8")
        completed = subprocess.run(
            [binary, "exec", "--diagnostic-format=json", "--max-vector-bytes", str(case.cap), path],
            capture_output=True, timeout=5,
        )
        check_outcome(completed, source, path, call_spans, case, predict(case))
    return len(handwritten), len(matrix)


def verify_behavioral_alternatives(binary, workspace, reference):
    """Reject four executable but incorrect interpretations of the fixture."""
    def finite(offset, count):
        return Operation("finite", offset, count)

    def signed(offset, count):
        return Operation("signed", offset, count)

    examples = (
        ("stitch(visible, values)", "stitch(values, visible)",
         Case("swapped", (finite(1, 2),), 80)),
        ("window(values, offset, count)", "window(values, 0, count)",
         Case("ignored-offset", (finite(1, 2),), 80)),
        ("stitch(visible, values)", "values",
         Case("charged-copy-removed", (finite(1, 2), finite(4, 0)), 111)),
        ("ints_to_vector(selected)", "ints_to_vector(entries)",
         Case("converted-backstore", (signed(1, 1),), 48)),
    )
    for old, new, case in examples:
        if reference.count(old) != 1:
            raise AssertionError(f"{case.name}: reference changes invalidated mutant location")
        source, _ = render(case, reference.replace(old, new))
        path = workspace / f"{case.name}.srp"
        path.write_text(source, encoding="utf-8")
        process = subprocess.run(
            [binary, "exec", "--diagnostic-format=json", "--max-vector-bytes", str(case.cap), path],
            capture_output=True, timeout=5,
        )
        if process.returncode != 0:
            raise AssertionError(f"{case.name}: mutation must execute, not merely fail compilation")
        expected = predict(case)
        if expected.code is None and process.stdout.decode() == expected.stdout:
            raise AssertionError(f"{case.name}: mutation survived the fixture")
    return len(examples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        binary = prepare_compiler(workspace, PIN, args.compiler_archive)
        authored, matrix = verify(binary, workspace)
        rejected = verify_behavioral_alternatives(binary, workspace, SOURCE.read_text(encoding="utf-8"))
    print(f"{VERSION}: {authored} authored and {matrix} generated native CLI checks.")
    print(f"{rejected} executable alternatives rejected by observed behavior.")
    print("Evidence is release-scoped Linux, not hosted CI or dataset promotion.")


if __name__ == "__main__":
    main()
