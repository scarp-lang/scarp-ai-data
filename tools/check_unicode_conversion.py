"""Release-pinned Unicode transformation and strict decimal qualification."""
import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import re
import subprocess
import tempfile

from check_window_resource_ledger import PIN, location
from individual_compiler import VERSION, prepare_compiler
from individual_record import decode_json

SOURCE = (Path(__file__).resolve().parents[1] /
          "candidates/alpha1/unicode-conversion/transform.srp")
WHITE_SPACE = "".join(map(chr, (
    *range(0x9, 0xE), 0x20, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B),
    0x2028, 0x2029, 0x202F, 0x205F, 0x3000,
)))
ASCII_DECIMAL = re.compile(r"[+-]?[0-9]+\Z", re.ASCII)
MIN_INTEGER, MAX_INTEGER = -(1 << 63), (1 << 63) - 1
DIAGNOSTIC_TEXT = {
    "empty": "text_replace requires a nonempty search pattern",
    "invalid": "invalid decimal text for numeric conversion",
    "range": "decimal text is outside the signed 64-bit integer range",
}


@dataclass(frozen=True)
class Rewrite:
    label: str
    target: str
    replacement: str

    def call(self):
        return "transform_label(" + ", ".join(
            literal(value) for value in (self.label, self.target, self.replacement)
        ) + ")"


@dataclass(frozen=True)
class Parse:
    text: str
    trim: bool

    def call(self):
        return f"decimal_field({literal(self.text)}, {str(self.trim).lower()})"


def literal(value):
    """Render only language-defined source escapes, not JSON Unicode escapes."""
    escapes = {'"': r'\"', "\\": r"\\", "\n": r"\n", "\r": r"\r", "\t": r"\t", "\0": r"\u{0}"}
    return '"' + "".join(escapes.get(char, char) for char in value) + '"'


def predict(case):
    if isinstance(case, Rewrite):
        if not case.target:
            return "", "empty"
        # split's left-to-right consuming separators are the independent
        # reference for replacement that never reprocesses inserted text.
        segments = case.label.strip(WHITE_SPACE).split(case.target)
        return case.replacement.join(segments), None
    raw = case.text.strip(WHITE_SPACE) if case.trim else case.text
    if not ASCII_DECIMAL.fullmatch(raw):
        return "", "invalid"
    parsed = int(raw, 10)
    if not MIN_INTEGER <= parsed <= MAX_INTEGER:
        return "", "range"
    return str(parsed), None


def authored_cases():
    return (
        (Rewrite(" aaXaaa ", "aa", "é"), ("éXéa", None)),
        (Rewrite("é é é", "é", "Q"), ("é Q é", None)),
        (Rewrite("\u3000\ufeffx\u200b\u00a0", "x", ""), ("\ufeff\u200b", None)),
        (Rewrite("🌾🌾🌾", "🌾🌾", "🌾🌾🌾"), ("🌾🌾🌾🌾", None)),
        (Rewrite("some label", "", "x"), ("", "empty")),
        (Parse("\u3000-9223372036854775808\u2029", True), ("-9223372036854775808", None)),
        (Parse("9223372036854775808", False), ("", "range")),
        (Parse("१२", True), ("", "invalid")),
        (Parse("\u200b+001", True), ("", "invalid")),
        (Parse(" -0 ", True), ("0", None)),
    )


def matrix_cases():
    rewrites = product(
        ("", "aaa", "🌾🌾🌾", "\tनमस्ते\u3000", "é é", "\ufeffé\u200b",
         "\u00a0\u2009", ' a"b\\c ', "x\0x", "\u0085a\u0085"),
        ("", "aa", "🌾🌾", "é", "é", "\0"),
        ("", "ZZ", "🌾\n", "\\é"),
    )
    raw = (
        "", "+", "-0", "001", "++1", "+0001", "-0001", "१२", "−1", "０",
        "0x12", "1_2", "0b1", "1.0", "1e0", "1\0", " 17 ", "\u0085+17 ",
        "\u200b17", "\ufeff17", "\u202817", "\u3000-2\u3000",
        "9223372036854775807", "9223372036854775808", "-9223372036854775808",
        "-9223372036854775809", "00000000000000000000000000000004",
    )
    yield from (Rewrite(*args) for args in rewrites)
    yield from (Parse(*args) for args in product(raw, (False, True)))


def render(case, reference):
    prefix = reference + '\n// स्वतंत्र 🔎\nprint("queued");\neprint("prior");\nprint('
    return prefix + case.call() + ");\n", len(prefix)


def diagnostic_site(case, source, fault):
    if fault == "empty":
        locator, focus = "text_replace(visible, target, replacement)", "target"
    elif case.trim:
        locator, focus = "text_to_integer(text_trim(raw))", "text_trim(raw)"
    else:
        locator, focus = "text_to_integer(raw)", "raw"
    return source.index(focus, source.index(locator)), len(focus)


def verify_result(case, source, path, call_offset, process, expected):
    result, fault = expected
    if not fault:
        streams = ("queued\n" + result + "\n", "prior\n")
        if (process.returncode, process.stdout.decode(), process.stderr.decode()) != (0, *streams):
            raise AssertionError(f"{case}: unexpected native streams {process}")
        return
    if process.returncode != 1 or process.stdout:
        raise AssertionError(f"{case}: malformed atomic result {process}")
    diag = decode_json(process.stderr)
    code = "E0034" if fault == "empty" else "E0044"
    if (diag["schema_version"], diag["code"], diag["message"]) != (1, code, DIAGNOSTIC_TEXT[fault]):
        raise AssertionError(f"{case}: diagnostic classification drifted {diag}")
    start, width = diagnostic_site(case, source, fault)
    if diag["primary"] != location(source, path, start, width):
        raise AssertionError(f"{case}: wrong blame location {diag}")
    call = case.call()
    function = call.split("(", 1)[0]
    related = [{"message": f"called funcra {function} here",
                "location": location(source, path, call_offset, len(call))}]
    if diag["related"] != related:
        raise AssertionError(f"{case}: incorrect caller {diag}")


def execute(binary, path, source):
    path.write_text(source, encoding="utf-8")
    return subprocess.run(
        [binary, "exec", "--diagnostic-format=json", path], capture_output=True, timeout=5,
    )


def verify(binary, workspace):
    references = SOURCE.read_text(encoding="utf-8")
    path = workspace / "unicode-conversion.srp"
    authored = authored_cases()
    for case, expected in authored:
        if predict(case) != expected:
            raise AssertionError(f"{case}: independent oracle conflicts with handwritten fixture")
    seen = set(case for case, _ in authored)
    matrix = tuple(case for case in matrix_cases() if case not in seen)
    for case, expected in (*authored, *((case, predict(case)) for case in matrix)):
        source, offset = render(case, references)
        verify_result(case, source, path, offset, execute(binary, path, source), expected)

    mutants = (
        ("text_trim(label)", "label", Rewrite("\u3000aaa\u3000", "aa", "z")),
        ("text_replace(visible, target, replacement)", "visible", Rewrite("aa", "aa", "z")),
        ("text_to_integer(text_trim(raw))", "text_to_integer(raw)", Parse(" 4 ", True)),
    )
    for old, new, case in mutants:
        source, _ = render(case, references.replace(old, new))
        process = execute(binary, path, source)
        result, _ = predict(case)
        if process.returncode == 0:
            if process.stdout.decode() == "queued\n" + result + "\n":
                raise AssertionError(f"{case}: wrong implementation survived")
        else:
            diag = decode_json(process.stderr)
            if process.returncode != 1 or diag["code"] != "E0044":
                raise AssertionError(f"{case}: mutant was not behaviorally rejected")
    return len(authored), len(matrix), len(mutants)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        binary = prepare_compiler(workspace, PIN, args.compiler_archive)
        authored, matrix, mutants = verify(binary, workspace)
    print(f"{VERSION}: {authored} authored + {matrix} matrix + {mutants} behavioral mutant checks.")
    print("Direct Linux release qualification only; not a candidate promotion.")


if __name__ == "__main__":
    main()
