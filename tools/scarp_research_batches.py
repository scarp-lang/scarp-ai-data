"""Bounded Scarp stdout batches with reusable source and output evidence."""
from scarp_research_release import require, run_command, sha256


def execute_rows(binary, directory, name, batch, source, render, prefix, limit, filename):
    require(0 < len(batch) <= limit, "unsupported batch size")
    path = directory / filename
    contents = (source + "\n" + "".join(render(name, row, i) for i, row in enumerate(batch))).encode()
    path.write_bytes(contents)
    result = run_command(
        binary, ["exec", "--max-steps", "1000000", "--max-prints", str(limit),
                 "--max-array-bytes", "2097152", "--", str(path)], directory,
    )
    require(result.returncode == 0 and not result.stderr,
            f"{name}: host did not execute candidate: {result.stderr.decode('utf-8', 'replace')}")
    lines = result.stdout.decode("utf-8").splitlines(keepends=True)
    require(len(lines) == len(batch), f"{name}: wrong number of output rows")
    seen = []
    for index, line in enumerate(lines):
        label = f"{prefix}{index} "
        require(line.startswith(label) and line.endswith("\n"), f"{name}: malformed output {index}")
        seen.append(line[len(label):-1])
    return seen, {"program_sha256": sha256(contents), "stdout_sha256": sha256(result.stdout)}
