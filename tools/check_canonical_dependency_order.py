"""Validate and replay the standalone canonical dependency order candidate."""

import argparse
import hashlib
import itertools
import json
import re
import subprocess
import tempfile
from pathlib import Path

from check_individual_lookup import no_duplicates, require
from individual_quality import validate_learning

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets/individual/0.0.8-alpha.1/canonical-dependency-order.json"
PIN = "0.0.8-alpha.1"
COMMIT = "1fb543716cdac3ecf99d271a071c3129cfc6ab86"
WINDOWS_EXE_SHA256 = "094ed463d5188b5b9b072dd4bd44f817caf64744842ba86db3cc7e3ce9aecfdb"
CHUNK = 16
MATCH = '''match on canonical_dependency_order({n}, src, dst) {{
    case Ok(value) {{
        match on value {{
            case Some(ordering) {{
                print("some", list_len(ordering));
                var j = 0;
                while j < list_len(ordering) {{
                    print(ordering[j]);
                    j += 1;
                }}
            }}
            case None {{ print("cycle"); }}
        }}
    }}
    case Err(reason) {{ print("error", reason); }}
}}
'''


def oracle(n, src, dst):
    if not 0 <= n <= 8:
        return "error vertex_count\n"
    if len(src) != len(dst) or len(src) > 64:
        return "error edge_shape\n"
    if any(not 0 <= vertex < n for vertex in (*src, *dst)):
        return "error edge_endpoint\n"
    # Enumerate lexicographically ordered permutations; intentionally independent
    # of the greedy availability algorithm in the Scarp reference.
    edges = tuple(zip(src, dst))
    for order in itertools.permutations(range(n)):
        pos = {vertex: i for i, vertex in enumerate(order)}
        if all(pos[a] < pos[b] for a, b in edges):
            return f"some {n}\n" + "".join(f"{vertex}\n" for vertex in order)
    return "cycle\n"


def harness(n, src, dst):
    def literal(seq):
        return "[list: " + (", ".join(map(str, seq)) if seq else "<integer>") + "]"

    a, b = literal(src), literal(dst)
    return (
        f"bind src = {a};\nbind dst = {b};\n"
        + MATCH.format(n=n)
        + f"assert(src == {a});\nassert(dst == {b});\n"
    )


def validate():
    data = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    require(data["id"] == "scarp-task-canonical-dependency-order", "task identity")
    pin = data["compiler"]
    require(pin["version"] == PIN and pin["commit"] == COMMIT, "release pin")
    require(data["validation"] == {"status": "pending"}, "review gate")
    require(data["license_status"] == "pending_review", "license review gate")
    require(data["reference"].startswith(data["signature"] + " {"), "signed reference")
    validate_learning(data)
    explicit = {}
    seen = set()
    for case in data["cases"]:
        name = case["id"]
        require(re.fullmatch(r"[a-z][a-z_0-9]*", name) and name not in explicit, "case identity")
        args = case["arguments"]
        require(set(args) == {"n", "src", "dst"}, f"{name}: argument fields")
        n, src, dst = args["n"], args["src"], args["dst"]
        require(type(src) is list and type(dst) is list and max(len(src), len(dst)) <= 65, f"{name}: list shape")
        require(all(type(x) is int and -(2**63) <= x < 2**63 for x in (n, *src, *dst)), f"{name}: exact integers")
        values = (n, tuple(src), tuple(dst))
        require(values not in seen and case["harness"] == harness(*values), f"{name}: duplicate or harness")
        want = {"exit_code": 0, "stdout": oracle(*values), "stderr": ""}
        require(type(case["expected"]["exit_code"]) is int and case["expected"] == want, f"{name}: oracle")
        explicit[name] = values
        seen.add(values)
    require(len(explicit) == 19, "curated case inventory")
    return data, explicit, seen


def domains():
    # Every directed graph on three labelled vertices, including self-edges,
    # plus every subset of the six ascending edges in a four-vertex DAG.
    for n, edges in (
        (3, tuple(itertools.product(range(3), repeat=2))),
        (4, tuple(itertools.combinations(range(4), 2))),
    ):
        for flags in itertools.product((False, True), repeat=len(edges)):
            chosen = tuple(edge for edge, use in zip(edges, flags) if use)
            yield n, tuple(a for a, _ in chosen), tuple(b for _, b in chosen)


def replay(compiler, data, explicit, seen):
    require(hashlib.sha256(compiler.read_bytes()).hexdigest() == WINDOWS_EXE_SHA256, "compiler SHA-256 mismatch")
    version = subprocess.run([str(compiler), "--version"], check=True, capture_output=True, text=True, timeout=15)
    require(version.stdout.strip() == f"scarp {PIN}" and not version.stderr, "compiler version mismatch")
    with tempfile.TemporaryDirectory(prefix="dependency-order-") as temporary:
        source = Path(temporary) / "input.srp"

        def execute(code):
            source.write_bytes(code.encode("utf-8"))
            p = subprocess.run(
                [str(compiler), "exec", "--max-steps", "100000", "--", str(source)],
                cwd=temporary, capture_output=True, text=True, encoding="utf-8",
                stdin=subprocess.DEVNULL, timeout=15,
            )
            require(p.returncode == 0 and not p.stderr, f"compiler failed: {p.returncode}: {p.stderr}")
            return p.stdout

        require(execute("print(42);\n") == "42\n", "smoke test")
        reference = data["reference"] + "\n"
        for name, values in explicit.items():
            require(execute(reference + harness(*values)) == oracle(*values), f"{name}: live result")

        generated = [values for values in domains() if values not in seen]
        for offset in range(0, len(generated), CHUNK):
            definitions, calls, output = [], [], []
            for index, values in enumerate(generated[offset:offset + CHUNK], offset):
                name = f"property_{index:04d}"
                marker = "@scarp-property:" + name
                definitions.append(f'funcra {name}() -> unit {{\nprint("{marker}");\n' + harness(*values) + "}\n")
                calls.append(name + "();\n")
                output.append(marker + "\n" + oracle(*values))
            require(execute(reference + "".join(definitions + calls)) == "".join(output), f"properties at {offset}")

        mutants = (
            ("reverse_edge", "forced_reverse_order",
             "dst[e] == v and not topo_has_vertex(placed, src[e])",
             "src[e] == v and not topo_has_vertex(placed, dst[e])"),
            ("choose_last_ready", "isolated_vertices", "while v < n and chosen < 0", "while v < n"),
            ("accept_partial_cycle", "cycle_after_a_prefix",
             "Ok(new option<list<integer>>::None())", "Ok(new option<list<integer>>::Some(placed))"),
        )
        for name, case, old, new in mutants:
            require(reference.count(old) == 1, f"{name}: ambiguous mutation")
            values = explicit[case]
            require(execute(reference.replace(old, new) + harness(*values)) != oracle(*values), f"{name}: mutant passed")

    print(f"{len(explicit)} curated cases, {len(generated)} exhaustive properties, {len(mutants)} rejected mutants")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="official Windows x64 v0.0.8-alpha.1 scarp.exe")
    args = parser.parse_args()
    data, explicit, seen = validate()
    print(f"{len(explicit)} curated case declarations match the independent oracle")
    if args.compiler:
        replay(args.compiler.resolve(strict=True), data, explicit, seen)
