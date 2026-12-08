"""Run source-backed research families using independent expected outcomes."""
import platform
from pathlib import Path
import tempfile

from scarp_research_batches import execute_rows
from scarp_research_release import PIN, VERSION, extract_compiler, require, run_command

def replay_family(archive, root, definition, candidates, expected, mutations,
                  harness, prefix, limit, stem, evidence_format):
    require(platform.system() == "Linux" and platform.machine() in ("AMD64", "x86_64"),
            "expected Linux x86-64")
    tasks, sources, hashes = definition(root)
    evidence = {"format":evidence_format, "mode":"direct_linux_x86_64",
                "compiler":PIN, "inputs":hashes, "tasks":{}}
    with tempfile.TemporaryDirectory(prefix=f"scarp-{stem}-proof-") as temporary:
        work = Path(temporary)
        binary, evidence["executable"] = extract_compiler(archive, work)
        version = run_command(binary, ["--version"], work)
        require(version.returncode == 0 and not version.stderr
                and version.stdout.decode().strip() == f"scarp {VERSION}", "version smoke mismatch")
        for name in sorted(tasks):
            source = sources[name]
            cases = tasks[name]["cases"]
            def run(rows, program=source):
                return execute_rows(binary, work, name, rows, program, harness,
                                    prefix, limit, f"{stem}-batch.srp")
            def compare(rows, values):
                require(len(rows) == len(values), f"{name}: row count")
                for args, actual in zip(rows, values):
                    want = expected(name, args)
                    require(want == actual, f"{name}/{args}: got {actual!r}, expected {want!r}")
            explicit = [item[1] for item in cases]
            values, raw_explicit = run(explicit)
            compare(explicit, values)
            all_rows = candidates(name)
            batches = []
            for offset in range(0, len(all_rows), limit):
                part = all_rows[offset:offset + limit]
                actual, digest = run(part)
                compare(part, actual)
                batches.append({"start":offset, "count":len(part), **digest})
            found = []
            fixtures = {label: args for label, args, _ in cases}
            for slug, label, before, after in mutations[name]:
                require(source.count(before) == 1, f"{name}/{slug}: mutation drift")
                args = fixtures[label]
                want = expected(name, args)
                observed, digest = run([args], source.replace(before, after))
                require(observed != [want], f"{name}/{slug}: mutant survived")
                found.append({"mutant":slug, "case_id":label, "actual":observed[0],
                              "expected":want, **digest})
            evidence["tasks"][name] = {"explicit":{"cases":len(cases), **raw_explicit},
                                       "generated":{"cases":len(all_rows), "batches":batches},
                                       "behaviorally_rejected_mutants":found}
    return evidence
