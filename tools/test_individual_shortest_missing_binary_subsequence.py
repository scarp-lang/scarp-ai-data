"""Cross-check missing words using subset enumeration and binary arch certificates."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_shortest_missing_binary_subsequence import (
    DATA, I64_MAX, I64_MIN, audit, expected, harness, sample_domain, word_count,
)


def all_subsequences(row):
    present = {()}
    for bit in row:
        present |= {previous + (bit,) for previous in present}
    return present


def brute_first_absent(row, present):
    return next(word for length in range(1, len(row) + 2)
                for word in product((0, 1), repeat=length) if word not in present)


def suffix_after(row, prefix):
    """Greedy embedding, or None if even the prefix is missing."""
    items = iter(row)
    for bit in prefix:
        if not any(value == bit for value in items):
            return None
    return tuple(items)


def binary_arches(row):
    """Count greedy disjoint segments that each contain both alphabet symbols."""
    arches, seen = 0, set()
    for bit in row:
        seen.add(bit)
        if len(seen) == 2:
            arches += 1
            seen.clear()
    return arches


class MissingBinarySubsequenceEvidence(unittest.TestCase):
    def test_count_and_answer_against_explicit_subsequence_sets(self):
        samples = 0
        for length in range(10):
            for row in product((0, 1), repeat=length):
                seen = all_subsequences(row)
                for width in range(length + 2):
                    self.assertEqual(word_count(row, width), sum(len(word) == width for word in seen), (row, width))
                first = "".join(map(str, brute_first_absent(row, seen)))
                self.assertEqual(expected(row), "ok " + first + "\n", row)
                samples += 1
        self.assertEqual(samples, 1023)

    def test_absence_shortest_length_and_lexicographic_certificate(self):
        _, curated, _ = audit()
        inputs = tuple(dict.fromkeys([*curated.values(), *sample_domain()]))
        certified = 0
        for row in inputs:
            answer = expected(row).rstrip("\n")
            if len(row) > 64:
                self.assertEqual(answer, "error length")
                continue
            if any(x not in (0, 1) for x in row):
                self.assertEqual(answer, "error alphabet")
                continue
            self.assertTrue(answer.startswith("ok "), row)
            word = tuple(map(int, answer[3:]))
            self.assertEqual(len(word), binary_arches(row) + 1, row)
            self.assertIsNone(suffix_after(row, word), row)
            # Every lex-smaller word agrees up to a 1 in the witness, flips
            # that bit to 0, then has an arbitrary continuation.
            for i, bit in enumerate(word):
                if bit == 1:
                    suffix = suffix_after(row, word[:i] + (0,))
                    self.assertIsNotNone(suffix, (row, word, i))
                    self.assertGreaterEqual(binary_arches(suffix), len(word) - i - 1, (row, word, i))
            certified += 1
        self.assertEqual(certified, 4851)

    def test_explicit_semantics_and_boundaries(self):
        self.assertEqual(expected(()), "ok 0\n")
        self.assertEqual(expected((0, 1)), "ok 00\n")
        self.assertEqual(expected((0, 1, 0)), "ok 11\n")
        self.assertEqual(expected((1, 1, 0, 0)), "ok 01\n")
        self.assertEqual(expected((0, 1, 1, 0)), "ok 000\n")
        self.assertEqual(expected((0, 1) * 32), "ok " + "0" * 33 + "\n")
        self.assertEqual(expected((I64_MAX,) + (1,) * 63), "error alphabet\n")
        self.assertEqual(expected((I64_MAX,) + (1,) * 64), "error length\n")
        self.assertIn("(-9223372036854775807 - 1)", harness((I64_MIN,)))
        self.assertIn("[list: <integer>]", harness(()))

    def test_audit_rejects_envelope_and_case_tampering(self):
        pristine = json.loads(DATA.read_text(encoding="utf-8"))
        variants = {
            "compiler": lambda data: data["compiler"].update(version="0.0.8-alpha.1"),
            "oracle": lambda data: data["provenance"].update(oracle="elsewhere"),
            "promotion": lambda data: data.update(validation={"status": "passed"}),
            "licensing": lambda data: data.update(license_status="approved"),
            "mutated_output": lambda data: data["cases"][0]["expected"].update(stdout="ok 1\n"),
            "bool_exit_status": lambda data: data["cases"][0]["expected"].update(exit_code=False),
            "duplicate": lambda data: data["cases"].append(deepcopy(data["cases"][0])),
            "wrong_label": lambda data: data["cases"][0].update(id="1-invalid"),
            "arguments": lambda data: data["cases"][0]["arguments"].update(xs=[True]),
            "outside_i64": lambda data: data["cases"][0]["arguments"].update(xs=[I64_MAX + 1]),
            "harness": lambda data: data["cases"][0].update(harness="print(0);"),
        }
        with TemporaryDirectory() as work:
            path = Path(work) / "candidate.json"
            for name, alter in variants.items():
                with self.subTest(name=name):
                    data = deepcopy(pristine)
                    alter(data)
                    path.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        audit(path)


if __name__ == "__main__":
    unittest.main()
