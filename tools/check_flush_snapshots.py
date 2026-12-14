"""Check stream-specific release flushes and persistent value capture on Linux."""
import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import subprocess
import tempfile

from check_inventory_and_tail import PIN, check_location, expected_location, failure_payload
from individual_compiler import VERSION, prepare_compiler

MODULE = (
    Path(__file__).resolve().parents[1] / "candidates/alpha1/flush-snapshots/snapshots.srp"
)
ENTRY = 'import "snapshots.srp" as snapshots;\n// सीमा 🌱\n'
LATE_FAULT = 'print(24 / 0);\n'
FLUSHES = ("none", "stdout", "stderr", "both")
MODES = ("check", "run", "run-interactive", "exec", "exec-interactive")


@dataclass(frozen=True)
class SnapshotCase:
    name: str
    original: tuple[int, int]
    changes: tuple[tuple[int, int], tuple[int, int]]
    flushes: tuple[str, str]
    fail: bool


def flush_list(which):
    if which not in FLUSHES:
        raise ValueError(f"invalid flush lane: {which}")
    if which == "none":
        return ()
    return ("stderr", "stdout") if which == "both" else (which,)


def render(case):
    left, right = case.original
    (first, reading), (second, next_reading) = case.changes
    lines = [
        ENTRY + f"var current = [array: {left}, {right}];",
        "bind original = current;",
        'print("पूर्व", current);',
        'ewrite("raw🌱", snapshots.arrange(current, true));',
        f"current = snapshots.rewrite(current, {first}, {reading});",
        "bind middle = current;",
        'eprint("मध्य", original, middle);',
    ]
    lines.extend(f"flush_{stream}();" for stream in flush_list(case.flushes[0]))
    lines.extend((
        f"current = snapshots.rewrite(current, {second}, {next_reading});",
        'print("अब", current, middle);',
        'eprint("अंत", current, original);',
    ))
    lines.extend(f"flush_{stream}();" for stream in flush_list(case.flushes[1]))
    lines.extend(('write("tail", snapshots.arrange(current, false));', 'eprint("done");'))
    return "\n".join((*lines, "")) + (LATE_FAULT if case.fail else "")


def versions(case):
    initial = dict(enumerate(case.original))
    (a, va), (b, vb) = case.changes
    previous = initial | {a: va}
    current = previous | {b: vb}
    return tuple(tuple(values.values()) for values in (initial, previous, current))


def box(pair):
    return "[array: {}, {}]".format(*pair)


def pair_text(pair):
    return "({}, {})".format(*pair)


def timeline(case):
    a, b, c = versions(case)
    return (
        ("stdout", f"पूर्व {box(a)}\n"),
        ("stderr", f"raw🌱 {pair_text(a[::-1])}"),
        ("stderr", f"मध्य {box(a)} {box(b)}\n"),
        *((lane, None) for lane in flush_list(case.flushes[0])),
        ("stdout", f"अब {box(c)} {box(b)}\n"),
        ("stderr", f"अंत {box(c)} {box(a)}\n"),
        *((lane, None) for lane in flush_list(case.flushes[1])),
        ("stdout", f"tail {pair_text(c)}"),
        ("stderr", "done\n"),
    )


def oracle(case, mode):
    """Commit selected stream events to a log; build both split and merged views."""
    if mode == "check":
        return b"", b"", b""
    live = mode in ("run-interactive", "exec", "exec-interactive")
    released, pending = [], []
    for lane, value in timeline(case):
        if value is not None:
            pending.append((lane, value))
        elif live:
            released.extend(event for event in pending if event[0] == lane)
            pending = [event for event in pending if event[0] != lane]
    if not case.fail:
        released.extend(pending)

    def joined(lane=None):
        return "".join(fragment for stream, fragment in released
                       if lane is None or stream == lane).encode("utf-8")

    return joined("stdout"), joined("stderr"), joined()


AUTHORED = (
    SnapshotCase("no-flush-atomic", (4, 9), ((1, 7), (0, 12)), ("none", "none"), True),
    SnapshotCase("stderr-early-only", (4, 9), ((1, 7), (0, 12)), ("stderr", "none"), True),
    SnapshotCase("stdout-late-keeps-frozen-array", (4, 9), ((1, 7), (0, 12)), ("none", "stdout"), True),
    SnapshotCase("both-in-order", (0, -5), ((0, 9), (0, -11)), ("both", "stderr"), False),
    SnapshotCase("zero-overrides-old-value", (-1, -1), ((1, 0), (0, 0)), ("stderr", "stdout"), False),
)


AUTHORED_EXPECTATIONS = (
    (0, "exec", b"", b""),
    (1, "exec", b"", "raw🌱 (9, 4)मध्य [array: 4, 9] [array: 4, 7]\n".encode()),
    (1, "run", b"", b""),
    (2, "exec", "पूर्व [array: 4, 9]\nअब [array: 12, 7] [array: 4, 7]\n".encode(), b""),
    (4, "check", b"", b""),
)


def matrix():
    assignments = (((0, 3), (1, -2)), ((1, 4), (1, 4)), ((1, 0), (0, 0)))
    for i, (initial, changes, first, second, fail) in enumerate(product(
        ((1, 9), (-3, 0)), assignments, FLUSHES, FLUSHES, (True, False),
    )):
        yield SnapshotCase(f"timeline-{i:03}", initial, changes, (first, second), fail)


def command(binary, mode):
    base = mode.split("-", 1)[0]
    flags = ["--interactive"] if mode.endswith("-interactive") else []
    return [binary, base, *flags, "--diagnostic-format=json", "--", "entry.srp"]


def verify_split(case, mode, completed):
    stdout, stderr, _ = oracle(case, mode)
    expected_code = 1 if case.fail else 0
    if completed.returncode != expected_code or completed.stdout != stdout:
        raise ValueError(f"{case.name}/{mode}: returned wrong status or stdout: {completed!r}")
    if not case.fail:
        if completed.stderr != stderr:
            raise ValueError(f"{case.name}/{mode}: stderr differs from the expected output")
        return
    if not completed.stderr.startswith(stderr):
        raise ValueError(f"{case.name}/{mode}: flushed stderr prefix differs")
    remaining = completed.stderr[len(stderr):]
    diagnostic = failure_payload(
        case.name, subprocess.CompletedProcess([], completed.returncode, b"", remaining), "E0008",
    )
    source = render(case)
    check_location(diagnostic["primary"], "entry.srp",
                   expected_location(source, "/", source.index(LATE_FAULT)))
    if diagnostic["related"]:
        raise ValueError(f"{case.name}/{mode}: fault at top level acquired unrelated frames")


def qualify(binary, root, case):
    (root / "entry.srp").write_bytes(render(case).encode())
    for mode in MODES:
        split = subprocess.run(command(binary, mode), cwd=root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=8, check=False)
        verify_split(case, mode, split)
    if case.fail:
        return len(MODES)
    relevant = ("exec", "run", "run-interactive")
    for mode in relevant:
        merged = subprocess.run(command(binary, mode), cwd=root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=8, check=False)
        if (merged.returncode, merged.stdout) != (0, oracle(case, mode)[2]):
            raise ValueError(f"{case.name}/{mode}: merged-descriptor order mismatch {merged!r}")
    return len(MODES) + len(relevant)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args(argv)
    cases = tuple(matrix())
    for index, mode, stdout, stderr in AUTHORED_EXPECTATIONS:
        if oracle(AUTHORED[index], mode)[:2] != (stdout, stderr):
            raise ValueError(f"{AUTHORED[index].name}: authored expectation contradicts the oracle")
    with tempfile.TemporaryDirectory(prefix="scarp-flush-snapshot-") as folder:
        root = Path(folder)
        compiler = prepare_compiler(root, PIN, args.compiler_archive)
        (root / MODULE.name).write_bytes(MODULE.read_bytes())
        total = sum(qualify(compiler, root, case) for case in AUTHORED + cases)
    print(f"{VERSION}: {len(AUTHORED)} authored, {len(cases)} matrix, {total} direct CLI invocations")
    print("Linux x86-64 redirected pipes only; no console or other release guarantee.")


if __name__ == "__main__":
    main()
