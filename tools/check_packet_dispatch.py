"""Qualify nested packet patterns and dependent arguments on Scarp alpha.1."""

import argparse
from dataclasses import dataclass
from itertools import permutations, product
import json
from pathlib import Path
import subprocess
import tempfile

from individual_compiler import ARCHIVE_SHA256, ARCHIVE_URL, COMMIT, VERSION, prepare_compiler
from individual_record import no_duplicates


MODULE = Path(__file__).resolve().parents[1] / "candidates/alpha1/packet-dispatch/decoder.srp"
IMPORT = 'import "decoder.srp" as wire;\n'
MAIN_PREFIX = IMPORT + "// ✨भारत\n"
MODULE_PREFIX = "// α🌍\n"
TRACE = '''funcra mark(name: string, number: integer) -> integer {
    print(name, number);
    return number;
}
'''
PIN = {"version": VERSION, "commit": COMMIT, "archive_url": ARCHIVE_URL,
       "archive_sha256": ARCHIVE_SHA256}


@dataclass(frozen=True)
class Call:
    name: str
    tag: str
    payload: tuple
    arguments: tuple[tuple[str, int], ...]


def quote(value):
    return json.dumps(value, ensure_ascii=False)


def mark(name, value):
    return f'mark({quote(name)}, {value})'


def packet_expr(call):
    if call.tag == "measured":
        first, second, label, flag = call.payload
        return (f'wire.measured(second: {mark("second", second)}, label: {quote(label)}, '
                f'first: {mark("first", first)}, flag: {mark("flag", flag)})')
    if call.tag == "supplied":
        return f'wire.supplied({mark("amount", call.payload[0])})'
    if call.tag == "skip":
        return 'wire.skipped()'
    raise ValueError(f"unknown packet tag: {call.tag}")


def render_call(call):
    ordered = [f"{name}: {packet_expr(call) if name == 'packet' else mark(name, value)}"
               for name, value in call.arguments]
    return (MAIN_PREFIX + TRACE + f'bind answer = wire.reconcile({", ".join(ordered)});\n'
            'print(answer[0]);\nprint(answer[1]);\n')


def oracle(call):
    values = dict(call.arguments)
    if len(values) != len(call.arguments) or not {"packet", "offset"} <= values.keys():
        raise ValueError("successful call must supply unique packet and offset arguments")
    if values.keys() - {"packet", "offset", "delta", "multiplier"}:
        raise ValueError("unexpected argument")
    offset = values["offset"]
    delta = values.get("delta", offset + 2)
    multiplier = values.get("multiplier", delta - offset)
    trace = []
    for name, value in call.arguments:
        if name != "packet":
            trace.append(f"{name} {value}")
        elif call.tag == "measured":
            first, second, _, flag = call.payload
            trace.extend((f"second {second}", f"first {first}", f"flag {flag}"))
        elif call.tag == "supplied":
            trace.append(f"amount {call.payload[0]}")
    if call.tag == "measured":
        first, second, label, flag = call.payload
        tally = first + second if flag > 0 else first - second
        score = (tally + offset) * multiplier + delta
    elif call.tag == "supplied":
        label, score = "supplied", call.payload[0] * multiplier + delta
    elif call.tag == "skip":
        label, score = "skipped", 0
    else:
        raise ValueError("unknown packet tag")
    return "\n".join((*trace, label, str(score), ""))


AUTHORED = (
    (Call("reordered-with-defaults", "measured", (5, 3, "भारत", 1),
          (("offset", 2), ("packet", 0))), "offset 2\nsecond 3\nfirst 5\nflag 1\nभारत\n24\n"),
    (Call("delta-recomputes-multiplier", "supplied", (4,),
          (("delta", 8), ("packet", 0), ("offset", 2))), "delta 8\namount 4\noffset 2\nsupplied\n32\n"),
    (Call("multiplier-before-offset", "measured", (-3, 2, "", 0),
          (("multiplier", -4), ("packet", 0), ("offset", 5))), "multiplier -4\nsecond 2\nfirst -3\nflag 0\noffset 5\n\n7\n"),
    (Call("skip-retains-explicit-effects", "skip", (),
          (("multiplier", 0), ("offset", -3), ("packet", 0), ("delta", -4))), "multiplier 0\noffset -3\ndelta -4\nskipped\n0\n"),
    (Call("all-values-overridden", "measured", (3, 7, "é🌍", -1),
          (("packet", 0), ("delta", -1), ("multiplier", 0), ("offset", 2))), "second 7\nfirst 3\nflag -1\ndelta -1\nmultiplier 0\noffset 2\né🌍\n-1\n"),
)


def call_matrix():
    for (tag, payload), offset, (delta, multiplier) in product(
        (("measured", (8, -1, "ग", 1)), ("measured", (-2, 5, "a|b", 0)),
         ("supplied", (-6,)), ("skip", ())),
        (-3, 0, 4), ((None, None), (7, None), (None, -2), (-4, 0)),
    ):
        args = [("packet", 0), ("offset", offset)]
        if delta is not None:
            args.append(("delta", delta))
        if multiplier is not None:
            args.append(("multiplier", multiplier))
        for ordered in permutations(args):
            yield Call(f"matrix-{tag}", tag, payload, ordered)


@dataclass(frozen=True)
class Span:
    file: str
    line_contains: str
    text: str
    occurrence: int = 0


@dataclass(frozen=True)
class Reject:
    name: str
    invocation: str
    code: str
    primary: Span
    related: tuple[Span, ...] = ()
    change: tuple[str, str] | None = None


VALID = 'print(wire.reconcile(wire.skipped(), 3));'
ARM = "case Measured({samples: [first, second], metadata: (label, flag)})"
DEF_DELTA = "delta: integer = offset + 2"
REJECTS = (
    Reject("duplicate-offset", 'print(wire.reconcile(wire.skipped(), 3, offset: 4));',
           "E0024", Span("main.srp", "offset: 4", "offset")),
    Reject("misspelled-packet", 'print(wire.reconcile(offset: 3, packett: wire.skipped()));',
           "E0024", Span("main.srp", "packett:", "packett")),
    Reject("missing-offset", 'print(wire.reconcile(packet: wire.skipped()));',
           "E0024", Span("main.srp", "packet:", "wire.reconcile")),
    Reject("positional-after-named", 'print(wire.reconcile(packet: wire.skipped(), 3));',
           "E0024", Span("main.srp", "packet:", "3")),
    Reject("unicode-offset-has-wrong-type", 'print(wire.reconcile(wire.skipped(), offset: "é"));',
           "E0015", Span("main.srp", "offset:", '"é"'),
           (Span("decoder.srp", "offset: integer,", "offset"),)),
    Reject("unused-array-pattern-has-wrong-shape", VALID,
           "E0015", Span("decoder.srp", "case Measured", "[first]"),
           change=(ARM, ARM.replace("[first, second]", "[first]"))),
    Reject("unknown-record-field-in-unselected-branch", VALID,
           "E0072", Span("decoder.srp", "case Measured", "wrong"),
           change=(ARM, ARM.replace("samples:", "wrong:"))),
    Reject("duplicate-record-field-with-first-use", VALID,
           "E0072", Span("decoder.srp", "case Measured", "samples", 1),
           (Span("decoder.srp", "case Measured", "samples"),),
           (ARM, ARM.replace("metadata:", "samples: _, metadata:"))),
    Reject("duplicate-binding-across-array-and-tuple", VALID,
           "E0011", Span("decoder.srp", "case Measured", "first", 1),
           (Span("decoder.srp", "case Measured", "first"),),
           (ARM, ARM.replace("(label, flag)", "(first, flag)"))),
    Reject("default-refers-to-later-parameter", VALID,
           "E0010", Span("decoder.srp", "delta: integer", "multiplier"),
           change=(DEF_DELTA, "delta: integer = multiplier + 2")),
    Reject("default-has-wrong-static-type", VALID,
           "E0015", Span("decoder.srp", "delta: integer", "true"),
           (Span("decoder.srp", "delta: integer", "delta"),),
           (DEF_DELTA, "delta: integer = true")),
)


def mutate(module, change):
    if change is None:
        return module
    old, new = change
    if module.count(old) != 1:
        raise ValueError("expected one mutation site")
    return module.replace(old, new)


def position(source, char_offset):
    prefix = source[:char_offset]
    return {"line": prefix.count("\n") + 1, "column": len(prefix.rsplit("\n", 1)[-1]) + 1}


def wanted_location(root, expectation):
    file = root / expectation.file
    source = file.read_bytes().decode("utf-8")
    hits = []
    cursor = 0
    for line in source.splitlines(keepends=True):
        if expectation.line_contains in line:
            start = -1
            for _ in range(expectation.occurrence + 1):
                start = line.find(expectation.text, start + 1)
                if start == -1:
                    raise ValueError("expected source fragment not found")
            hits.append(cursor + start)
        cursor += len(line)
    if len(hits) != 1:
        raise ValueError("expected source fragment must identify one line")
    start, = hits
    end = start + len(expectation.text)
    return {"path": str(file), "span": [len(source[:start].encode()), len(source[:end].encode())],
            "start": position(source, start), "end": position(source, end)}


def command(binary, entry, mode):
    args = [str(binary), mode, "--diagnostic-format=json"]
    if mode == "exec":
        args.extend(("--max-steps", "100000"))
    args.extend(("--", str(entry)))
    return subprocess.run(args, cwd=entry.parent, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=10)


def reject_matches(root, case, result):
    if (result.returncode, result.stdout) != (1, b""):
        return False
    diag = json.loads(result.stderr, object_pairs_hook=no_duplicates)
    if (diag["code"], diag["schema_version"], diag["severity"], diag["span_encoding"],
            diag["column_encoding"], diag["position_base"]) != (
                case.code, 1, "error", "utf-8-bytes", "unicode-scalar", 1,
            ):
        return False
    if diag["primary"] != wanted_location(root, case.primary):
        return False
    return [item["location"] for item in diag["related"]] == [
        wanted_location(root, span) for span in case.related
    ]


def qualify(archive, root):
    binary = prepare_compiler(root, PIN, archive)
    module = MODULE_PREFIX + MODULE.read_text(encoding="utf-8")
    decoder, entry = root / "decoder.srp", root / "main.srp"
    decoder.write_bytes(module.encode("utf-8"))
    matrix = tuple(call_matrix())
    for case, expected in (*AUTHORED, *((case, oracle(case)) for case in matrix)):
        if oracle(case) != expected:
            raise ValueError(f"authored output mismatch: {case}")
        entry.write_bytes(render_call(case).encode("utf-8"))
        observed = command(binary, entry, "exec")
        if (observed.returncode, observed.stdout, observed.stderr) != (0, expected.encode(), b""):
            raise ValueError(f"release call mismatch: {case!r}: {observed!r}")
    entry.write_bytes((MAIN_PREFIX + VALID + "\n").encode("utf-8"))
    baseline = command(binary, entry, "verify")
    if (baseline.returncode, baseline.stdout, baseline.stderr) != (0, b"", b""):
        raise ValueError(f"clean static validation failed: {baseline!r}")
    for case in REJECTS:
        decoder.write_bytes(mutate(module, case.change).encode("utf-8"))
        entry.write_bytes((MAIN_PREFIX + case.invocation + "\n").encode("utf-8"))
        observed = command(binary, entry, "verify")
        if not reject_matches(root, case, observed):
            raise ValueError(f"{case.name}: diagnostic mismatch: {observed!r}")
    return len(AUTHORED), len(matrix), len(REJECTS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", type=Path, required=True)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="scarp-packet-dispatch-") as tmp:
        authored, calls, rejects = qualify(options.compiler_archive, Path(tmp))
    print(f"{VERSION}: {authored} authored calls, {calls} ordered call combinations, "
          f"{rejects} static rejections and one verify control")
    print("Direct Linux x86-64 release validation; candidate only.")


if __name__ == "__main__":
    main()
