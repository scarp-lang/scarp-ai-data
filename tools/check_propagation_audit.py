"""Replay Option/Result early returns, postconditions, and call accounting on alpha.1."""
import argparse
from collections import Counter
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import subprocess
import tempfile

from check_unicode_conversion import literal
from check_window_resource_ledger import PIN, location
from individual_compiler import VERSION, prepare_compiler
from individual_record import decode_json

ROOT = Path(__file__).resolve().parents[1] / "candidates/alpha1/propagation-audit"
PREFIX = '\n// प्रतिवेदन 🌾\nprint("queued");\neprint("pending");\n'


@dataclass(frozen=True)
class Plan:
    source: str
    name: str
    presenter: str
    first: str
    second: str
    predicate: str


PLANS = {
    "result": Plan("settlement.srp", "settle", "present",
                   "admission(amount, accept_first)", "pricing(first, accept_second)",
                   "accepts_return(result, gate)"),
    "option": Plan("selection.srp", "select", "show",
                   "open_phase(first, name)", "validate_phase(second, opened)",
                   "accepts_selection(result, gate)"),
}


@dataclass(frozen=True)
class Case:
    family: str
    value: int | str
    first: bool
    second: bool
    gate: int
    calls: int

    def invocation(self):
        first, second = str(self.first).lower(), str(self.second).lower()
        if self.family == "result":
            return f"settle({self.value}, {first}, {second}, {self.gate})"
        return f"select({first}, {second}, {literal(self.value)}, {self.gate})"


@dataclass(frozen=True)
class Failure:
    code: str
    message: str
    focus: str
    enclosing: str | None


def render(case, reference):
    plan = PLANS[case.family]
    invocation = case.invocation()
    return reference + PREFIX + f"{plan.presenter}({invocation});\n"


def state_route(case):
    """Pure abstract route; no Scarp execution or parser is used as the oracle."""
    if not case.first:
        return "missing-first"
    if not case.second:
        return "missing-second"
    return "ready"


def effects(case, state):
    """Model only the visited events and the externalized payload."""
    effect = ["queued"]
    if case.family == "result":
        effect.append(f"admission {case.value}")
        if state == "missing-first":
            effect.append(f"rejected admission {case.value}")
            return effect
        accepted = case.value + 2
        effect.append(f"pricing {accepted}")
        if state == "missing-second":
            effect.append(f"rejected pricing {accepted}")
            return effect
        final = accepted * 3
        return [*effect, f"completed {final}", f"settled {final}"]
    effect.append(f"open {case.value}")
    if state == "missing-first":
        return [*effect, "absent"]
    effect.append(f"validate {case.value}")
    if state == "missing-second":
        return [*effect, "absent"]
    return [*effect, f"assembled {case.value}", f"selected {case.value} {len(case.value)}"]


def oracle(case):
    plan = PLANS[case.family]
    invoke = case.invocation()
    route = state_route(case)
    # Propagation, pattern selection, and scalar builtins do not add calls.
    functions = [(invoke, None), (plan.first, invoke)]
    if route != "missing-first":
        functions.append((plan.second, invoke))
    functions.append((plan.predicate, invoke))
    blocked = case.gate == (1 if route == "ready" else 2)
    if not blocked:
        functions.append((f"{plan.presenter}({invoke})", None))
    if case.calls < len(functions):
        focus, enclosing = functions[case.calls]
        return Failure("E0027", f"total function call limit of {case.calls} exceeded",
                       focus, enclosing)
    if blocked:
        return Failure("E0026", f"ensures contract failed in funcra {plan.name}",
                       f"ensures {plan.predicate};", invoke)
    return "\n".join((*effects(case, route), ""))


def make_cases():
    authored = (
        (Case("result", -3, False, True, 0, 4), "queued\nadmission -3\nrejected admission -3\n"),
        (Case("result", 9, True, False, 0, 5), "queued\nadmission 9\npricing 11\nrejected pricing 11\n"),
        (Case("result", 0, True, True, 0, 5), "queued\nadmission 0\npricing 2\ncompleted 6\nsettled 6\n"),
        (Case("option", "वन🌾", True, True, 0, 5),
         "queued\nopen वन🌾\nvalidate वन🌾\nassembled वन🌾\nselected वन🌾 3\n"),
        (Case("option", "", False, True, 0, 4), "queued\nopen \nabsent\n"),
        (Case("option", "é", True, False, 0, 5), "queued\nopen é\nvalidate é\nabsent\n"),
    )
    seeds = set(case for case, _ in authored)
    matrix = []
    for family, values in (
        ("result", (-99, -1, 0, 1, 50)),
        ("option", ("", "é", "é", "वन🌾", 'a"b\\c', "two\nrows")),
    ):
        for args in product(values, (False, True), (False, True), (0, 1, 2), range(7)):
            case = Case(family, *args)
            if case not in seeds:
                matrix.append(case)
    return authored, tuple(matrix)


def run(binary, path, source, mode, limits=()):
    path.write_text(source, encoding="utf-8")
    return subprocess.run([binary, mode, "--diagnostic-format=json", *limits, path],
                          capture_output=True, timeout=5)


def check_diag(process, code, message, primary, related):
    if process.returncode != 1 or process.stdout:
        raise AssertionError("an atomic fault must discard previous stdout")
    observed = decode_json(process.stderr)
    columns = ("schema_version", "code", "message", "primary", "related")
    if tuple(observed[key] for key in columns) != (1, code, message, primary, related):
        raise AssertionError(f"native fault no longer matches exact source evidence: {observed}")


def compare(case, source, path, process, expect):
    if isinstance(expect, str):
        actual = (process.returncode, process.stdout.decode(), process.stderr.decode())
        if actual != (0, expect, "pending\n"):
            raise AssertionError(f"{case}: output or selected trace mismatch: {actual!r}")
        return
    call_index = source.rindex(expect.focus)
    primary = location(source, path, call_index, len(expect.focus))
    related = []
    if expect.enclosing:
        caller_index = source.rindex(expect.enclosing)
        plan = PLANS[case.family]
        related.append({"message": f"called funcra {plan.name} here",
                        "location": location(source, path, caller_index, len(expect.enclosing))})
    check_diag(process, expect.code, expect.message, primary, related)


def static_rejections():
    return (
        ("pure funcra wrong_result(incoming: result<integer, string>) -> result<integer, integer> "
         "{ bind value = incoming?; return new result<integer, integer>::Ok(value); }",
         "cannot propagate variant result<integer, string> from a funcra returning "
         "variant result<integer, integer>", "wrong_result"),
        ("pure funcra wrong_option(incoming: option<integer>) -> result<integer, string> "
         "{ bind value = incoming?; return new result<integer, string>::Ok(value); }",
         "cannot propagate variant option<integer> from a funcra returning "
         "variant result<integer, string>", "wrong_option"),
        ("bind denied = (new option<integer>::None())?;",
         "propagation is only valid inside funcra", None),
        ("pure funcra wrong_mut(incoming: option<integer>) -> option<integer> "
         "{ var value = incoming?; return new option<integer>::Some(value); }",
         "propagation binding must use bind, not var", None),
    )


def diagnose_static(binary, path):
    tests = static_rejections()
    for body, message, owner in tests:
        source = "// अलग 🌾\n" + body + "\n"
        outcome = run(binary, path, source, "verify")
        primary = location(source, path, source.index("?"), 1)
        related = [] if not owner else [
            {"message": "the enclosing result type is declared here",
             "location": location(source, path, source.index(owner), len(owner))}
        ]
        check_diag(outcome, "E0021", message, primary, related)
    return len(tests)


def executable_alternatives(binary, path, references):
    candidates = (
        (Case("result", 2, False, True, 0, 6),
         "admission(amount, accept_first)?", "admission(amount, true)?"),
        (Case("option", "🌾", True, False, 0, 6),
         "validate_phase(second, opened)?", "validate_phase(true, opened)?"),
        (Case("result", 2, True, True, 2, 6),
         "case Ok(_) { return gate != 1; }", "case Ok(_) { return gate != 2; }"),
        (Case("option", "वन", False, True, 1, 6),
         "case None { return gate != 2; }", "case None { return gate != 1; }"),
    )
    for case, wrong, replacement in candidates:
        if references[case.family].count(wrong) != 1:
            raise AssertionError("exact replacement target must occur once")
        src = render(case, references[case.family].replace(wrong, replacement, 1))
        process = run(binary, path, src, "exec", ("--max-calls", str(case.calls)))
        if process.returncode == 0:
            if process.stdout.decode() == oracle(case):
                raise AssertionError(f"incorrect propagation or policy survived: {case}")
        elif process.returncode != 1 or decode_json(process.stderr)["code"] != "E0026":
            raise AssertionError(f"mutant must execute; unexpected static or unrelated failure: {case}")
    return len(candidates)


def verify(binary, workspace):
    references = {family: (ROOT / plan.source).read_text(encoding="utf-8")
                  for family, plan in PLANS.items()}
    path = workspace / "case.srp"
    authored, matrix = make_cases()
    for case, fixture in authored:
        if oracle(case) != fixture:
            raise AssertionError(f"hand fixture and state oracle disagree: {case}")
    coverage = Counter()
    for case, expected in (*authored, *((case, oracle(case)) for case in matrix)):
        source = render(case, references[case.family])
        process = run(binary, path, source, "exec", ("--max-calls", str(case.calls)))
        compare(case, source, path, process, expected)
        coverage["success" if isinstance(expected, str) else expected.code] += 1
    return len(authored), len(matrix), diagnose_static(binary, path), executable_alternatives(
        binary, path, references,
    ), dict(sorted(coverage.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        binary = prepare_compiler(workspace, PIN, args.compiler_archive)
        authored, matrix, static, mutants, coverage = verify(binary, workspace)
    print(f"{VERSION}: {authored} authored + {matrix} matrix + {static} static rejects + {mutants} behavioral mutants.")
    print(f"Native execution coverage: {coverage}")
    print("Actual pinned Linux release; no hosted CI or candidate promotion.")


if __name__ == "__main__":
    main()
