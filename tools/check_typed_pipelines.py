"""Qualify unpromoted typed-pipeline candidates with the pinned Linux compiler."""

import argparse
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import subprocess
import tempfile

from individual_compiler import (
    ARCHIVE_SHA256,
    ARCHIVE_URL,
    COMMIT,
    VERSION,
    prepare_compiler,
)


SOURCES = Path(__file__).resolve().parents[1] / "candidates/alpha1/typed-pipelines"
PIN = {
    "version": VERSION,
    "commit": COMMIT,
    "archive_url": ARCHIVE_URL,
    "archive_sha256": ARCHIVE_SHA256,
}
MODULES = ("quote.srp", "identity.srp", "ticket.srp", "choice.srp")


@dataclass(frozen=True)
class Case:
    task: str
    label: str
    arguments: tuple
    expected: tuple[str, ...]


def quote_oracle(manual, catalog, floor, ceiling):
    if floor > ceiling:
        return ("contract",)
    if manual is None and catalog is None:
        return ("absent",)
    source, price = ("catalog", catalog) if manual is None else ("manual", manual)
    if not floor <= price <= ceiling:
        return ("invalid", source)
    return ("selected", str(price))


def ticket_oracle(badge, label, copies):
    checks = ((badge > 0, "id"), (bool(label), "label"), (copies in range(5), "copies"))
    for accepted, reason in checks:
        if not accepted:
            return ("error", reason)
    return ("issued", "|".join([label] * copies))


def scalar(value):
    return str(value).lower() if type(value) is bool else str(value)


def choice_oracle(kind, fresh, cached, cache_allowed):
    if fresh is not None:
        return ("fresh", scalar(fresh))
    if cache_allowed and cached is not None:
        return ("cached", scalar(cached))
    return ("missing", "<no payload>")


ORACLES = {"quote": quote_oracle, "ticket": ticket_oracle, "choice": choice_oracle}


def explicit_cases():
    return (
        Case("quote", "missing-is-success", (None, None, -1, 1), ("absent",)),
        Case("quote", "manual-zero-at-floor", (0, 4, 0, 4), ("selected", "0")),
        Case("quote", "manual-rejects-without-fallback", (-1, 4, 0, 4), ("invalid", "manual")),
        Case("quote", "catalog-rejects-outside-ceiling", (None, 5, 0, 4), ("invalid", "catalog")),
        Case("quote", "catalog-equals-both-bounds", (None, 5, 5, 5), ("selected", "5")),
        Case("quote", "inverted-even-when-absent", (None, None, 2, 1), ("contract",)),
        Case("ticket", "id-before-label-and-copies", (0, "", -1), ("error", "id")),
        Case("ticket", "label-before-copies", (9, "", 5), ("error", "label")),
        Case("ticket", "copies-upper-rejection", (9, "x", 5), ("error", "copies")),
        Case("ticket", "zero-copies-is-issued", (9, "x", 0), ("issued", "")),
        Case("ticket", "unicode-and-pipe-preserved", (1, "🌍|क", 2), ("issued", "🌍|क|🌍|क")),
        Case("ticket", "embedded-newline-preserved", (1, "a\nb", 2), ("issued", "a\nb|a\nb")),
        Case("choice", "fresh-false-is-present", ("boolean", False, True, False), ("fresh", "false")),
        Case("choice", "fresh-beats-allowed-cache", ("boolean", False, True, True), ("fresh", "false")),
        Case("choice", "cache-zero-is-present", ("integer", None, 0, True), ("cached", "0")),
        Case("choice", "deny-even-present-cache", ("integer", None, 0, False), ("missing", "<no payload>")),
        Case("choice", "fresh-empty-is-present", ("string", "", "stored", True), ("fresh", "")),
        Case("choice", "cache-empty-is-present", ("string", None, "", True), ("cached", "")),
        Case("choice", "allow-but-both-missing", ("string", None, None, True), ("missing", "<no payload>")),
    )


def matrix_cases():
    groups = {
        "quote": (
            (manual, catalog, floor, ceiling)
            for manual, catalog in product((None, -2, 0, 2), repeat=2)
            for floor, ceiling in ((-2, 2), (0, 0), (2, -2))
        ),
        "ticket": product((-2, 0, 1), ("", "a", "नमस्ते", 'a"b', "a\\b"), (-1, 0, 1, 4, 5)),
        "choice": (
            (kind, fresh, cached, allowed)
            for kind, values in (
                ("integer", (None, -7, 0)),
                ("boolean", (None, False, True)),
                ("string", (None, "", "日本🌍")),
            )
            for fresh, cached, allowed in product(values, values, (False, True))
        ),
    }
    already = {(case.task, case.arguments) for case in explicit_cases()}
    for task, arguments in groups.items():
        for index, values in enumerate(arguments):
            if (task, values) not in already:
                yield Case(task, f"matrix-{index:03}", values, ORACLES[task](*values))


def literal(value):
    if type(value) is str:
        # Raw Unicode; JSON spelling for these selected quotes, slashes and LF.
        return json.dumps(value, ensure_ascii=False)
    return scalar(value)


def option(kind, value):
    variant = "None()" if value is None else f"Some({literal(value)})"
    return f"new option<{kind}>::{variant}"


def render(case):
    lines = [f'import "{case.task}.srp" as pipeline;', 'print("begin");']
    if case.task == "quote":
        manual, catalog, floor, ceiling = case.arguments
        args = (option("integer", manual), option("integer", catalog), str(floor), str(ceiling))
        call = f'pipeline.quote({", ".join(args)})'
        lines.extend((
            f"bind answer = {call};",
            'match on answer {',
            '  case Err(reason) { print("invalid"); print(reason); }',
            '  case Ok(value) {',
            '    match on value {',
            '      case None { print("absent"); }',
            '      case Some(price) { print("selected"); print(price); }',
            '    }',
            '  }',
            '}',
        ))
    elif case.task == "ticket":
        args = ", ".join(map(literal, case.arguments))
        lines.extend((
            f"bind answer = pipeline.issue({args});",
            'match on answer {',
            '  case Ok(payload) { print("issued"); print(payload); }',
            '  case Err(reason) { print("error"); print(reason); }',
            '}',
        ))
    elif case.task == "choice":
        kind, fresh, cached, cache_allowed = case.arguments
        args = (option(kind, fresh), option(kind, cached), literal(cache_allowed))
        lines.extend((
            f'bind answer = pipeline.choose({", ".join(args)});',
            'print(answer[0]);',
            'match on answer[1] {',
            '  case Some(payload) { print(payload); }',
            '  case None { print("<no payload>"); }',
            '}',
        ))
    else:
        raise ValueError(f"unrecognized task: {case.task}")
    lines.append('print("end");')
    return "\n".join(lines) + "\n"


def expected_output(case):
    return "\n".join(("begin", *case.expected, "end", ""))


def has_source(location, file, fragment):
    if Path(location["path"]) != file:
        return False
    start, end = location["span"]
    source = file.read_bytes()
    return 0 <= start < end <= len(source) and source[start:end].decode("utf-8") == fragment


def matches(case, result, root, entry):
    stdout = result.stdout.decode("utf-8")
    if case.expected != ("contract",):
        return (result.returncode, stdout, result.stderr) == (0, expected_output(case), b"")
    if result.returncode != 1 or stdout:
        return False
    diagnostics = result.stderr.decode("utf-8").splitlines()
    if len(diagnostics) != 1:
        return False
    diag = json.loads(diagnostics[0])
    if (diag["code"], diag["schema_version"], diag["span_encoding"]) != ("E0026", 1, "utf-8-bytes"):
        return False
    if not has_source(diag["primary"], root / "quote.srp", "needs floor <= ceiling;"):
        return False
    call = next(line for line in render(case).splitlines() if line.startswith("bind answer = "))
    return len(diag["related"]) == 1 and has_source(
        diag["related"][0]["location"], entry, call.removeprefix("bind answer = ").removesuffix(";")
    )


@dataclass(frozen=True)
class Mutation:
    name: str
    module: str
    old: str
    new: str
    rejection_case: str


MUTATIONS = (
    Mutation("replace-inclusive-floor", "quote.srp", "value < floor", "value <= floor", "manual-zero-at-floor"),
    Mutation("ignore-explicit-price", "quote.srp", 'return checked(value, floor, ceiling, "manual");',
             'return checked(0, floor, ceiling, "manual");', "manual-rejects-without-fallback"),
    Mutation("skip-inverted-contract", "quote.srp", "needs floor <= ceiling;", "needs true;", "inverted-even-when-absent"),
    Mutation("accept-fifth-copy", "ticket.srp", "copies > 4", "copies > 5", "copies-upper-rejection"),
    Mutation("prefer-copy-error", "ticket.srp",
             "    bind admitted: record identity.Badge = identity.admit(id, label)?;\n"
             "    bind count: integer = check_copies(copies)?;",
             "    bind count: integer = check_copies(copies)?;\n"
             "    bind admitted: record identity.Badge = identity.admit(id, label)?;", "id-before-label-and-copies"),
    Mutation("disable-cache", "choice.srp", "if cache_allowed {", "if false {", "cache-empty-is-present"),
    Mutation("ignore-cache-policy", "choice.srp", "if cache_allowed {", "if true {", "deny-even-present-cache"),
)


def mutate(source, mutation):
    if source.count(mutation.old) != 1:
        raise ValueError(f"{mutation.name} did not identify a unique source site")
    return source.replace(mutation.old, mutation.new, 1)


def execute(binary, entry):
    return subprocess.run(
        [str(binary), "exec", "--max-steps", "100000", "--diagnostic-format=json", "--", str(entry)],
        cwd=entry.parent,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=10,
    )


def qualify(archive, root):
    binary = prepare_compiler(root, PIN, archive)
    entry = root / "main.srp"
    for name in MODULES:
        (root / name).write_bytes((SOURCES / name).read_bytes())
    authored = explicit_cases()
    matrix = tuple(matrix_cases())
    selected = {case.label: case for case in authored}
    for case in (*authored, *matrix):
        if ORACLES[case.task](*case.arguments) != case.expected:
            raise ValueError(f"{case.task}/{case.label}: hand-authored output disagrees with the oracle")
        entry.write_bytes(render(case).encode("utf-8"))
        result = execute(binary, entry)
        if not matches(case, result, root, entry):
            raise ValueError(f"{case.task}/{case.label}: release result differs: {result!r}")
    for mutation in MUTATIONS:
        case = selected[mutation.rejection_case]
        path = root / mutation.module
        original = path.read_text(encoding="utf-8")
        path.write_bytes(mutate(original, mutation).encode("utf-8"))
        try:
            entry.write_bytes(render(case).encode("utf-8"))
            result = execute(binary, entry)
            if result.returncode != 0 or result.stderr:
                raise ValueError(f"{mutation.name}: mutant did not execute successfully: {result!r}")
            if matches(case, result, root, entry):
                raise ValueError(f"{mutation.name}: candidate case did not reject the mutant")
        finally:
            path.write_bytes(original.encode("utf-8"))
    return len(authored), len(matrix), len(MUTATIONS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", type=Path, required=True,
                        help="Local tar.gz for the pinned Scarp Linux x86-64 release")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="scarp-typed-pipelines-") as tmp:
        counts = qualify(args.compiler_archive, Path(tmp))
    print(f"{VERSION}: {counts[0]} authored cases, {counts[1]} matrix cases, {counts[2]} behavioral mutations")
    print("Direct Linux CLI qualification only. These candidates remain unpromoted.")


if __name__ == "__main__":
    main()
