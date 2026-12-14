"""Qualify immutable inventories and tail contracts on official Scarp alpha.1 Linux."""
import argparse
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import subprocess
import tempfile

from individual_compiler import ARCHIVE_SHA256, ARCHIVE_URL, COMMIT, VERSION, prepare_compiler
from individual_record import decode_json

ROOT = Path(__file__).resolve().parents[1] / "candidates/alpha1"
PIN = {"version": VERSION, "commit": COMMIT, "archive_url": ARCHIVE_URL,
       "archive_sha256": ARCHIVE_SHA256}
INVENTORY = ("cell.srp", "write.srp", "read.srp", "counterfeit.srp")
INVENTORY_PREFIX = (
    'import "cell.srp" as shape;\nimport "write.srp" as ledger;\n'
    'import "read.srp" as query;\n// प्रमाण 🌾\n'
)
TAIL_PREFIX = (
    'import "fold.srp" as fold;\n// प्रमाण 🌾\n'
    'print("prior output");\neprint("prior error");\n'
)


def quote(key):
    return json.dumps(key, ensure_ascii=False)


@dataclass(frozen=True)
class InventoryCase:
    name: str
    edits: tuple[tuple[str, int | None], ...]
    observations: tuple[tuple[int, str], ...]


def render_inventory(case):
    lines = [INVENTORY_PREFIX, 'bind version_0 = [map: <string, record shape.Cell>];']
    for i, (key, delta) in enumerate(case.edits, start=1):
        if delta is None:
            change = f'ledger.remove(version_{i-1}, {quote(key)})'
        else:
            change = f'ledger.apply(version_{i-1}, {quote(key)}, {delta})'
        lines.append(f'bind version_{i} = {change};')
    for number, (version, key) in enumerate(case.observations):
        lines.append(f'bind item_{number} = query.lookup(version_{version}, {quote(key)});')
        lines.append(f'print(item_{number}[0], item_{number}[1], list_len(item_{number}[2]));')
        lines.append(f'repeat list_len(item_{number}[2]) as i {{ print(item_{number}[2][i]); }}')
    return "\n".join((*lines, ""))


def expected_inventory(case):
    lines = []
    for version, key in case.observations:
        # Independent query of the original event list. Delete is an
        # epoch boundary; reading a prior epoch cannot see subsequent edits.
        prefix = case.edits[:version]
        barrier = max((i for i, (other, action) in enumerate(prefix)
                       if other == key and action is None), default=-1)
        trail = tuple(action for other, action in prefix[barrier + 1:]
                      if other == key and action is not None)
        lines.append(f'{"true" if trail else "false"} {sum(trail)} {len(trail)}\n')
        lines.extend(f"{delta}\n" for delta in trail)
    return "".join(lines).encode("utf-8")


AUTHORED_INVENTORY = (
    (InventoryCase("empty", (), ((0, ""),)), b"false 0 0\n"),
    (InventoryCase("zero-is-stored", (("x", 0),), ((0, "x"), (1, "x"))),
     b"false 0 0\ntrue 0 1\n0\n"),
    (InventoryCase("delete-and-restore",
                   (("z", 3), ("z", -3), ("z", None), ("z", -7)),
                   ((4, "z"), (2, "z"), (3, "z"), (1, "z"))),
     b"true -7 1\n-7\ntrue 0 2\n3\n-3\nfalse 0 0\ntrue 3 1\n3\n"),
    (InventoryCase("unicode-is-exact",
                   (("é", 2), ("é", 3), ("", 4), ("é", None), ("☀", 5)),
                   ((5, ""), (5, "é"), (5, "é"), (5, "☀"), (1, "é"))),
     b"true 4 1\n4\nfalse 0 0\ntrue 3 1\n3\ntrue 5 1\n5\ntrue 2 1\n2\n"),
    (InventoryCase("absent-delete-preserves-other-key",
                   (("東京", None), ("☀", 11), ("東京", None), ("☀", -1)),
                   ((3, "☀"), (4, "☀"), (0, "☀"), (4, "東京"))),
     b"true 11 1\n11\ntrue 10 2\n11\n-1\nfalse 0 0\nfalse 0 0\n"),
)


def inventory_matrix():
    operations = (("", 0), ("", None), ("é", 5), ("é", None), ("é", -3))
    # Vary insertion, replacement and deletion across all three positions.
    observations = tuple(product((3, 1, 2, 0), ("é", "", "unseen")))
    for n, edits in enumerate(product(operations, repeat=3)):
        yield InventoryCase(f"snapshot-{n:03}", edits, observations)


@dataclass(frozen=True)
class TailCase:
    name: str
    function: str
    remaining: int
    acc: int
    third: int | None
    max_calls: int
    relocated: bool = False

    def call(self):
        if self.function == "advance":
            extra = "" if self.third is None else f", prefix: {self.third}"
            return f"fold.advance(acc: {self.acc}, remaining: {self.remaining}{extra})"
        return f"fold.verify_limit({self.remaining}, {self.acc}, {self.third})"

    def source(self):
        return TAIL_PREFIX + f"print({self.call()});\n"


def expected_tail(case):
    """Scan logical frames rather than reproducing recursion or defaults."""
    if case.function == "advance":
        phase = case.remaining * (case.remaining + 1) // 2
        acc_values = [case.acc + phase - r * (r + 1) // 2
                      for r in range(case.remaining, -1, -1)]
    else:
        acc_values = [case.acc + index * case.third for index in range(case.remaining + 1)]
    if case.remaining < 0:
        acc_values = [case.acc]
    for count, value in enumerate(acc_values):
        if count == case.max_calls:
            return "E0027", count, None
        if case.remaining < 0:
            return "E0026", count, "needs remaining >= 0;"
        if value > 500:
            return "E0026", count, "needs acc <= 500;"
    answer = acc_values[-1]
    if case.function == "advance":
        answer = case.third if case.remaining == 0 and case.third is not None else answer + 2
    return None, len(acc_values) - 1, answer


AUTHORED_TAIL = (
    (TailCase("zero-explicit-default-override", "advance", 0, 7, 0, 1), (None, 0, 0)),
    (TailCase("default-recomputed-after-transfer", "advance", 6, 7, 0, 7), (None, 6, 30)),
    (TailCase("before-initial-call", "verify_limit", 0, 0, 0, 0, True),
     ("E0027", 0, None)),
    (TailCase("first-precondition-wins", "verify_limit", -1, 501, 2, 1, True),
     ("E0026", 0, "needs remaining >= 0;")),
    (TailCase("later-precondition", "verify_limit", 8, 494, 2, 9, True),
     ("E0026", 4, "needs acc <= 500;")),
    (TailCase("meter-before-failing-precondition", "verify_limit", 8, 494, 2, 4, True),
     ("E0027", 4, None)),
    (TailCase("deep-transfer-depth-one", "verify_limit", 2500, 17, 0, 2501), (None, 2500, 17)),
    (TailCase("deep-transfer-counted", "verify_limit", 2500, 17, 0, 2500, True),
     ("E0027", 2500, None)),
)


def tail_matrix():
    for n, (remaining, acc, step, budget) in enumerate(product(
        (0, 1, 3, 7), (496, 499, 500, 501), (-2, 0, 2), (1, 3, 8),
    )):
        yield TailCase(f"tail-{n:03}", "verify_limit", remaining, acc, step, budget, n % 2 == 0)
    for n, (remaining, acc, override) in enumerate(product((0, 2, 5), (0, 498), (None, -8, 0))):
        yield TailCase(f"defaults-{n:03}", "advance", remaining, acc, override, remaining + 1)


def coordinate(text, index):
    before = text[:index]
    return {"line": before.count("\n") + 1, "column": len(before.rsplit("\n", 1)[-1]) + 1}


def expected_location(text, marker, start_at=0):
    first = text.index(marker, start_at)
    last = first + len(marker)
    return {"span": [len(text[:first].encode("utf-8")), len(text[:last].encode("utf-8"))],
            "start": coordinate(text, first), "end": coordinate(text, last)}


def check_location(location, path, expected):
    if Path(location["path"]).name != path:
        raise ValueError(f"wrong diagnostic file: expected {path!r}")
    if any(location[key] != value for key, value in expected.items()):
        raise ValueError(f"wrong location for {path!r}: {location!r}")


def check_success(case_name, proc, expected, stderr=b""):
    if (proc.returncode, proc.stdout, proc.stderr) != (0, expected, stderr):
        raise ValueError(f"{case_name}: output mismatch: actual {proc!r}, expected {expected!r} / {stderr!r}")


def failure_payload(case_name, proc, code):
    if proc.returncode == 0 or proc.stdout != b"":
        raise ValueError(f"{case_name}: non-atomic or successful rejection")
    try:
        payload = decode_json(proc.stderr)
    except ValueError as exc:
        raise ValueError(f"{case_name}: stderr is not one diagnostic object") from exc
    if (payload["code"], payload["severity"], payload["span_encoding"],
        payload["column_encoding"], payload["position_base"]) != (code, "error", "utf-8-bytes", "unicode-scalar", 1):
        raise ValueError(f"{case_name}: wrong diagnostic {payload!r}")
    return payload


MARKERS = {
    "advance": "advance(acc: acc + remaining, remaining: remaining - 1)",
    "verify_limit": "verify_limit(remaining - 1, acc + step, step)",
}


def check_tail(case, proc, module):
    code, depth, marker = expected_tail(case)
    entry = case.source()
    if code is None:
        check_success(case.name, proc, f"prior output\n{marker}\n".encode(), b"prior error\n")
        return
    diag = failure_payload(case.name, proc, code)
    declaration = module.index("funcra " + case.function + "(")
    recursive = expected_location(module, MARKERS[case.function], declaration)
    call_site = expected_location(entry, case.call())
    if code == "E0027":
        check_location(diag["primary"], "fold.srp" if depth else "entry.srp",
                       recursive if depth else call_site)
    else:
        check_location(diag["primary"], "fold.srp", expected_location(module, marker, declaration))
    related = tuple(item["location"] for item in diag["related"])
    frames = depth + int(code == "E0026")
    if min(frames, 16) != len(related):
        raise ValueError(f"{case.name}: wrong diagnostic call-trace length")
    for index, location in enumerate(related):
        if index == frames - 1:
            check_location(location, "entry.srp", call_site)
        else:
            check_location(location, "fold.srp", recursive)


def native(binary, work, source, *limits):
    (work / "entry.srp").write_bytes(source.encode("utf-8"))
    return subprocess.run(
        [binary, "exec", "--diagnostic-format=json", *limits, "--", "entry.srp"],
        cwd=work,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=8,
        check=False,
    )


def copy_family(source, work, files):
    work.mkdir()
    for name in files:
        (work / name).write_bytes((source / name).read_bytes())



NOMINAL_CASE = (
    'import "counterfeit.srp" as other;\nimport "read.srp" as query;\n'
    '// समान आकृति, अलग घोषणा 🌾\nprint("withheld"); eprint("withheld");\n'
    'bind counterfeit = [map: "one": other.empty()];\n'
    'print(query.lookup(counterfeit, "one"));\n'
)


def check_nominal(compiler, stock):
    observed = native(compiler, stock, NOMINAL_CASE)
    diag = failure_payload("unrelated-nominal-cell", observed, "E0015")
    argument = expected_location(NOMINAL_CASE, "counterfeit", NOMINAL_CASE.index("print(query"))
    check_location(diag["primary"], "entry.srp", argument)
    related = diag["related"]
    if len(related) != 1:
        raise ValueError("nominal mismatch must identify the imported parameter")
    source = (stock / "read.srp").read_text(encoding="utf-8")
    check_location(related[0]["location"], "read.srp",
                   expected_location(source, "state", source.index("funcra lookup")))


@dataclass(frozen=True)
class Mutation:
    file: str
    before: str
    after: str


def verify_mutant(binary, work, mutation, source, reference):
    path = work / mutation.file
    original = path.read_bytes()
    text = original.decode("utf-8")
    if text.count(mutation.before) != 1:
        raise ValueError(f"{mutation.file}: mutation anchor is not unique")
    try:
        path.write_bytes(text.replace(mutation.before, mutation.after, 1).encode("utf-8"))
        mutated = native(binary, work, source)
        if mutated.returncode != 0 or (mutated.stdout, mutated.stderr) == reference:
            raise ValueError(f"{mutation.file}: mutant must execute and produce different output")
    finally:
        path.write_bytes(original)


def mutation_controls(binary, stock, tail):
    view = AUTHORED_INVENTORY[2][0]
    stock_source = render_inventory(view)
    stock_expect = (expected_inventory(view), b"")
    for mutation in (
        Mutation("cell.srp", "list_push(previous->trail, delta)", "previous->trail"),
        Mutation("write.srp", "map_remove(state, key)", "state"),
    ):
        verify_mutant(binary, stock, mutation, stock_source, stock_expect)
    transfer = AUTHORED_TAIL[1][0]
    tail_source = transfer.source()
    verify_mutant(
        binary, tail,
        Mutation("fold.srp",
                 "advance(acc: acc + remaining, remaining: remaining - 1)",
                 "advance(acc: acc + remaining, remaining: remaining - 1, prefix: prefix)"),
        tail_source, (b"prior output\n30\n", b"prior error\n"),
    )
    return 3


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", required=True, type=Path)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="scarp-inventory-tail-") as directory:
        temp = Path(directory)
        binary = prepare_compiler(temp, PIN, args.compiler_archive)
        stock, tail = temp / "stock", temp / "tail"
        copy_family(ROOT / "versioned-inventory", stock, INVENTORY)
        copy_family(ROOT / "contract-tail-fold", tail, ("fold.srp",))
        for case, expected in AUTHORED_INVENTORY:
            if expected_inventory(case) != expected:
                raise ValueError(f"{case.name}: authored inventory contradicts oracle")
            check_success(case.name, native(binary, stock, render_inventory(case)), expected)
        inventories = tuple(inventory_matrix())
        for case in inventories:
            check_success(case.name, native(binary, stock, render_inventory(case)), expected_inventory(case))
        original = (tail / "fold.srp").read_text(encoding="utf-8")
        for case, expected in AUTHORED_TAIL:
            if expected_tail(case) != expected:
                raise ValueError(f"{case.name}: authored tail case contradicts oracle")
        tails = tuple(tail_matrix())
        for case in tuple(case for case, _ in AUTHORED_TAIL) + tails:
            module = ("// α 🌾 वृक्ष\n" if case.relocated else "") + original
            (tail / "fold.srp").write_bytes(module.encode())
            actual = native(binary, tail, case.source(), "--max-call-depth", "1",
                            "--max-calls", str(case.max_calls))
            check_tail(case, actual, module)
        check_nominal(binary, stock)
        mutations = mutation_controls(binary, stock, tail)
    print(f"{VERSION}: {len(AUTHORED_INVENTORY) + len(AUTHORED_TAIL)} authored and "
          f"{len(inventories) + len(tails)} matrix cases, one nominal identity rejection, "
          f"{mutations} behavioral mutant rejects")
    print("Direct Linux x86-64 release CLI only. These candidates are not promoted.")


if __name__ == "__main__":
    main()
