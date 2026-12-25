"""Independently validate exact threshold witnesses and fail-closed records."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from check_shortest_sum_threshold_span import (
    CAP, MAX, MIN, audit, harness, shortest, systematic,
)


def direct(values, threshold):
    """Enumerate every actual sum, then choose the smallest (width, start)."""
    if len(values) > CAP:
        return "length"
    admissible = []
    for start in range(len(values)):
        total = 0
        for end in range(start + 1, len(values) + 1):
            total += values[end - 1]
            if total >= threshold:
                admissible.append((end - start, start, end, total))
    if not admissible:
        return "no_span"
    _, start, end, total = min(admissible)
    return start, end, total


class ShortestSumThresholdEvidence(unittest.TestCase):
    def test_complete_ternary_domain_and_wide_seeded_cases(self):
        cases = list(systematic())
        self.assertEqual(len(cases), 12191)
        self.assertEqual(len(set(cases)), len(cases))
        for values, threshold in cases:
            self.assertEqual(shortest(values, threshold), direct(values, threshold), (values, threshold))

    def test_signed_quinary_exhaustion_independent_domain(self):
        count = 0
        for length in range(6):
            for values in product((-5, -1, 0, 1, 5), repeat=length):
                for threshold in (-6, -5, -2, 0, 2, 5, 6, 9):
                    self.assertEqual(shortest(values, threshold), direct(values, threshold))
                    count += 1
        self.assertEqual(count, 31248)

    def test_promoting_threshold_only_cannot_improve_witness_rank(self):
        rng = random.Random(805419)
        thresholds = range(-12, 13)
        for size in range(65):
            for _ in range(8):
                row = tuple(rng.randrange(-9, 10) for _ in range(size))
                priorities = []
                for threshold in thresholds:
                    result = shortest(row, threshold)
                    if result == "no_span":
                        priorities.append((CAP + 1, 0))
                    else:
                        start, end, total = result
                        self.assertGreater(end, start)
                        self.assertEqual(sum(row[start:end]), total)
                        self.assertGreaterEqual(total, threshold)
                        priorities.append((end - start, start))
                self.assertEqual(priorities, sorted(priorities))

    def test_extreme_exact_sums_and_empty_distinction(self):
        self.assertEqual(shortest((MAX - 1, MAX - 1), MAX), (0, 2, 2 * (MAX - 1)))
        self.assertEqual(shortest((MIN, MAX - 1, MAX - 1, MIN), MAX), (1, 3, 2 * (MAX - 1)))
        self.assertEqual(shortest((MIN,) * 64, MAX), "no_span")
        self.assertEqual(shortest((MIN,), MIN), (0, 1, MIN))
        self.assertEqual(shortest((), MIN), "no_span")
        self.assertEqual(shortest((MIN,) * 65, MIN), "length")
        self.assertIn("[list: <integer>], (-9223372036854775807 - 1)", harness((), MIN))

    def test_corrupt_fixture_is_rejected(self):
        data, labels, _ = audit()
        self.assertEqual(len(labels), 31)
        corruptions = {
            "compiler": lambda x: x["compiler"].update(commit="a" * 40),
            "license": lambda x: x.update(license_status="approved"),
            "validation": lambda x: x.update(validation={"status": "passed"}),
            "promotion": lambda x: x.update(intended_use="released"),
            "oracle": lambda x: x["provenance"].update(oracle="unknown"),
            "signature": lambda x: x.update(signature="pure funcra other() -> integer"),
            "harness": lambda x: x["cases"][0].update(harness="print(0);"),
            "duplicate": lambda x: x["cases"].append(deepcopy(x["cases"][0])),
            "arg_encoding": lambda x: x["cases"][0]["arguments"].update(threshold="+0"),
            "arg_overflow": lambda x: x["cases"][0]["arguments"].update(threshold=str(MAX + 1)),
            "arg_extra": lambda x: x["cases"][0]["arguments"].update(duration="0"),
            "empty_ok": lambda x: x["cases"][0]["expected"].update(stdout="ok 0 0 0\n"),
            "bool_exit": lambda x: x["cases"][0]["expected"].update(exit_code=False),
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.json"
            for label, mutate in corruptions.items():
                with self.subTest(label=label):
                    changed = deepcopy(data)
                    mutate(changed)
                    path.write_text(json.dumps(changed), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        audit(path)


if __name__ == "__main__":
    unittest.main()
