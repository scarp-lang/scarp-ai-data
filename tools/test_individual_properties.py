"""Independent domain and report-integrity checks for systematic qualification."""
import copy
import hashlib
import itertools
import math
import unittest
from check_individual_batch import DATA_DIR, read, check_all, expected_output
from individual_properties import cases, chunks, domains, canonical, identity, verify_task, MIN, MAX


class PropertyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        first = DATA_DIR / "safe-list-index.json"
        cls.rows = [(first, read(first)), *check_all()]
        cls.by_name = {p.stem: (p, d) for p, d in cls.rows}

    def test_deterministic_disjoint_inputs_for_every_task(self):
        for path, data in self.rows:
            with self.subTest(task=path.stem):
                generated = cases(path.stem, data, expected_output)
                self.assertEqual(generated, cases(path.stem, data, expected_output))
                keys = [canonical(c["arguments"]) for c in generated]
                self.assertEqual(len(keys), len(set(keys)))
                self.assertFalse(set(keys) & {canonical(c["arguments"]) for c in data["cases"]})

    def test_every_factorial_input_and_exact_recurrence(self):
        path, data = self.by_name["exact-factorial"]
        all_inputs = {c["arguments"]["n"] for c in data["cases"]}
        all_inputs.update(c["arguments"]["n"] for c in cases(path.stem, data, expected_output))
        self.assertTrue(set(range(101)) <= all_inputs)
        self.assertTrue({MIN, MAX} <= all_inputs)
        for n in range(1, 101):
            a = int(expected_output(path.stem, {"n":n}).split()[1])
            b = int(expected_output(path.stem, {"n":n-1}).split()[1])
            self.assertEqual(a, n*b)

    def test_median_exhaustive_small_extreme_grid(self):
        values = list(domains("median-three-integers"))
        self.assertEqual(len(values), 125)
        for arg in values:
            xs = list(map(int, arg["values"]))
            answer = int(expected_output("median-three-integers", arg))
            self.assertIn(answer, xs)
            self.assertGreaterEqual(sum(x <= answer for x in xs), 2)
            self.assertGreaterEqual(sum(x >= answer for x in xs), 2)

    def test_fraction_contract_independently(self):
        for arg in domains("normalize-rational"):
            n, d = arg["n"], arg["d"]
            output = expected_output("normalize-rational", arg)
            if not d:
                self.assertEqual(output, "error zero_denominator\n")
            else:
                _, p, q = output.split()
                p, q = int(p), int(q)
                self.assertGreater(q, 0)
                self.assertEqual(math.gcd(abs(p), q), 1)
                self.assertEqual(p*d, q*n)

    def test_all_nine_key_payload_type_pairs(self):
        args = list(domains("generic-map-lookup"))
        self.assertEqual(len({(a["k"], a["v"]) for a in args}), 9)
        for kind, payload in {(a["k"], a["v"]) for a in args}:
            group = [a for a in args if a["k"] == kind and a["v"] == payload]
            self.assertTrue(any(not a["xs"] for a in group))
            self.assertTrue(any(a["xs"] for a in group))

    def fixture(self):
        path, data = self.by_name["median-three-integers"]
        planned = list(chunks(path.stem, data, expected_output))
        report = {"task":data["id"], "dataset_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                  "case_count":sum(len(c["case_ids"]) for c in planned),
                  "chunks":[{**identity(c), "actual":copy.deepcopy(c["expected"]), "passed":True} for c in planned]}
        return path, data, report

    def test_report_consistency_and_tamper_rejection(self):
        path, data, report = self.fixture()
        self.assertEqual(verify_task(path, data, report, expected_output), report["case_count"])
        for change in (
            lambda r: r["chunks"][0].update(offset=False),
            lambda r: r["chunks"][0].update(offset=0.0),
            lambda r: r["chunks"][0]["expected"].update(exit_code=False),
            lambda r: r["chunks"][0]["expected"].update(exit_code=0.0),
            lambda r: r["chunks"].pop(),
            lambda r: r["chunks"][0].update(source_sha256="0"*64),
            lambda r: r["chunks"][0].update(arguments_sha256="0"*64),
            lambda r: r["chunks"][0]["actual"].update(stdout="forged\n"),
            lambda r: r["chunks"][0]["actual"].update(exit_code=False),
            lambda r: r.update(dataset_sha256="0"*64),
            lambda r: r.update(case_count=r["case_count"]+1),
            lambda r: r["chunks"].reverse(),
        ):
            with self.subTest(change=change):
                bad = copy.deepcopy(report)
                change(bad)
                with self.assertRaises(ValueError):
                    verify_task(path, data, bad, expected_output)


if __name__ == "__main__":
    unittest.main()
