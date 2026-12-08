"""Verify observably ordered records, isolated patterns, and snapshot rollback."""
import argparse
from dataclasses import dataclass
from itertools import permutations, product
from pathlib import Path
import subprocess
import tempfile

from check_window_resource_ledger import PIN, location
from individual_compiler import VERSION, prepare_compiler
from individual_record import decode_json

SOURCE = Path(__file__).resolve().parents[1] / "candidates/alpha1/record-order/board.srp"
FIELD_SOURCE = {
    "history": 'history: [array: observe("h0", next - 1), observe("h1", next)]',
    "title": 'title: "Panel 🌾"',
    "extent": 'extent: (observe("x", next + 1), observe("y", next + 2) / (if fail { 0 } else { 1 }))',
}
SOURCE_FIELDS = ("history", "title", "extent")
DECLARATION_FIELDS = ("title", "extent", "history")
FAULT_DIVISION = ' / (if fail'
UPDATED = 'updated new Board {title: "new", extent: (300, 400), history: [array: 100, 200]}'
PREFIX = '\n// घटनाक्रम 🌾\nprint("queued");\neprint("pending");\n'


@dataclass(frozen=True)
class Case:
    order: tuple[str, ...]
    next: int
    fail: bool

    def call(self):
        return f"consume({self.next}, {str(self.fail).lower()})"


def arranged(reference, order):
    """Substitute just the constructor body, not the canonical declaration."""
    slots = tuple(FIELD_SOURCE[field] for field in SOURCE_FIELDS)
    src = ",\n        ".join(slots)
    if reference.count(src) != 1:
        raise AssertionError("reference constructor no longer has the designated field block")
    return reference.replace(src, ",\n        ".join(FIELD_SOURCE[field] for field in order), 1)


def render(reference, case):
    return arranged(reference, case.order) + PREFIX + f"display({case.call()});\n"


def oracle(case):
    """Derive visible writes from a field-to-effect map, then canonical projections."""
    x, y = case.next + 1, case.next + 2
    previous, last = case.next - 1, case.next
    if case.fail:
        return "", "E0008"
    effects = {
        "history": (f"h0 {previous}", f"h1 {last}"),
        "title": (),
        "extent": (f"x {x}", f"y {y}"),
    }
    trace = tuple(event for field in case.order for event in effects[field])
    canonical_fields = {
        "title": '"Panel 🌾"',
        "extent": f"({x}, {y})",
        "history": f"[array: {previous}, {last}]",
    }
    canonical = ", ".join(f"{field}: {canonical_fields[field]}" for field in DECLARATION_FIELDS)
    return "\n".join((
        "queued", *trace, f"inner {x} {y + 11}", f"snapshot {previous} {y}",
        "reserved new Board {" + canonical + "}", UPDATED, "",
    )), None


def command(binary, path, source, mode="exec"):
    path.write_text(source, encoding="utf-8")
    return subprocess.run([binary, mode, "--diagnostic-format=json", path],
                          capture_output=True, timeout=5)


def check_runtime(case, path, source, observed):
    expected, code = oracle(case)
    if code is None:
        if (observed.returncode, observed.stdout.decode(), observed.stderr.decode()) != (
            0, expected, "pending\n",
        ):
            raise AssertionError(f"{case}: construction or isolation failed {observed}")
        return
    if observed.returncode != 1 or observed.stdout:
        raise AssertionError(f"{case}: partial publication or missing runtime fault {observed}")
    diagnostic = decode_json(observed.stderr)
    start = source.index("/", source.index(FAULT_DIVISION))
    call = case.call()
    caller = source.rindex(call)
    check_diagnostic(
        diagnostic, code, "division by zero", location(source, path, start, 1),
        [{"message": "called funcra consume here", "location": location(source, path, caller, len(call))}],
    )


def check_diagnostic(diagnostic, code, message, primary, related):
    expected = (1, code, message, primary, related)
    got = tuple(diagnostic[field] for field in ("schema_version", "code", "message", "primary", "related"))
    if got != expected:
        raise AssertionError(f"record diagnostic drifted: {diagnostic}")


def check_dormant_patterns(binary, path, reference):
    invalid = (
        ("if false { bind {extent: (same, same)} = consume(1, false); }\n",
         "same", "E0011", 'binding "same" occurs more than once in a pattern', True),
        ("if false { bind {extents: hidden} = consume(1, false); }\n",
         "extents", "E0072", 'Board has no field "extents"', False),
    )
    for body, focus, code, message, related in invalid:
        source = reference + PREFIX.split("print(", 1)[0] + body
        observation = command(binary, path, source, "verify")
        if observation.returncode != 1 or observation.stdout:
            raise AssertionError("a dormant arm with an invalid pattern was accepted")
        diag = decode_json(observation.stderr)
        primary = location(source, path, source.rindex(focus), len(focus))
        prior = []
        if related:
            first = source.index(focus, len(reference))
            prior.append({"message": "the first occurrence is here",
                          "location": location(source, path, first, len(focus))})
        check_diagnostic(diag, code, message, primary, prior)
    return len(invalid)


def verify(binary, temporary):
    reference = SOURCE.read_text(encoding="utf-8")
    path = temporary / "board.srp"
    hand = Case(SOURCE_FIELDS, 9, False)
    fixture = (
        'queued\nh0 8\nh1 9\nx 10\ny 11\ninner 10 22\nsnapshot 8 11\n'
        'reserved new Board {title: "Panel 🌾", extent: (10, 11), history: [array: 8, 9]}\n'
        'updated new Board {title: "new", extent: (300, 400), history: [array: 100, 200]}\n'
    )
    if oracle(hand) != (fixture, None):
        raise AssertionError("handwritten recorder disagrees with oracle")
    matrix = tuple(Case(*row) for row in product(
        permutations(DECLARATION_FIELDS), (-99, -1, 0, 9, 10000), (False, True),
    ) if Case(*row) != hand)
    for case in (hand, *matrix):
        source = render(reference, case)
        check_runtime(case, path, source, command(binary, path, source))

    mutants = (
        ('observe("h0", next - 1)', 'observe("h0", next + 1)'),
        ('print("snapshot", first, bottom)', 'print("snapshot", first, local->extent[1])'),
        ('print("inner", left, bottom)', 'print("inner", left, bottom - 11)'),
    )
    for before, after in mutants:
        source = render(reference, hand).replace(before, after)
        result = command(binary, path, source)
        if result.returncode != 0 or result.stdout.decode() == fixture:
            raise AssertionError(f"mutation must execute and then show different behavior: {before}")
    static_fails = check_dormant_patterns(binary, path, reference)
    return len(matrix), static_fails, len(mutants)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        temporary = Path(tmp)
        binary = prepare_compiler(temporary, PIN, args.compiler_archive)
        matrix, static, mutants = verify(binary, temporary)
    print(f"{VERSION}: 1 authored + {matrix} matrix + {static} static + {mutants} mutant runs.")
    print("Actual pinned Linux release; standalone candidate, not promoted data.")


if __name__ == "__main__":
    main()
