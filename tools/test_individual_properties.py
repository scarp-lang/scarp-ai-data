"""Independent domain and report-integrity checks for systematic qualification."""
import copy
from contextlib import redirect_stdout
import io
import hashlib
import itertools
import math
import re
from subprocess import TimeoutExpired
import unittest
from check_individual_batch import DATA_DIR, read, check_all, expected_output
from individual_properties import cases, chunks, domains, canonical, identity, run_properties, verify_task, CHUNK_SIZE, MIN, MAX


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

    def test_encoded_runs_reconstruct_input_without_adjacent_equal_groups(self):
        slug = "encode-integer-runs"
        path, data = self.by_name[slug]
        generated = cases(path.stem, data, expected_output)
        original = [item["arguments"] for item in data["cases"]]
        all_args = [*original, *(item["arguments"] for item in generated)]
        self.assertGreater(len(generated), 100)
        self.assertEqual(sorted(len(args["xs"]) for args in original)[-2:], [64, 64])
        for args in all_args:
            with self.subTest(xs=args["xs"]):
                header, *tail = expected_output(slug, args).splitlines()
                pairs = [row.split() for row in tail]
                self.assertEqual(int(header), len(pairs))
                keys = [key for key, _ in pairs]
                counts = [int(count) for _, count in pairs]
                self.assertTrue(all(count > 0 for count in counts))
                self.assertTrue(all(a != b for a, b in zip(keys, keys[1:])))
                rebuilt = [key for key, count in zip(keys, counts) for _ in range(count)]
                self.assertEqual(rebuilt, args["xs"])

    def test_signed_extreme_and_reappearing_values_produce_separate_runs(self):
        args = {"xs": list(map(str, [MIN, MIN, MAX, MIN]))}
        self.assertEqual(expected_output("encode-integer-runs", args),
                         f"3\n{MIN} 2\n{MAX} 1\n{MIN} 1\n")

    def test_stable_merge_preserves_every_payload_and_per_key_source_order(self):
        slug = "merge-sorted-runs"
        path, data = self.by_name[slug]
        inputs = [c["arguments"] for c in data["cases"]] + [c["arguments"] for c in cases(path.stem, data, expected_output)]
        self.assertGreater(len(inputs), 100)
        for args in inputs:
            with self.subTest(args=args):
                header, *lines = expected_output(slug, args).splitlines()
                rows = [line.split(" ", 1) for line in lines]
                source = args["left"] + args["right"]
                self.assertEqual(int(header), len(source))
                self.assertEqual(len(rows), len(source))
                self.assertEqual([int(key) for key, _ in rows], sorted(int(key) for key, _ in source))
                for key in {key for key, _ in source}:
                    self.assertEqual([payload for k, payload in rows if k == key],
                                     [payload for k, payload in source if k == key])

    def test_equal_range_partitions_sorted_inputs(self):
        slug = "sorted-equal-range"
        for args in domains(slug):
            with self.subTest(args=args):
                values = list(map(int, args["xs"]))
                target = int(args["target"])
                lo, hi = map(int, expected_output(slug, args).split())
                self.assertTrue(0 <= lo <= hi <= len(values))
                self.assertTrue(all(value < target for value in values[:lo]))
                self.assertTrue(all(value > target for value in values[hi:]))
                self.assertEqual(values[lo:hi], [target] * (hi - lo))

    def test_intersection_output_respects_multiplicity_and_symmetry(self):
        slug = "sorted-multiset-intersection"
        for args in domains(slug):
            with self.subTest(args=args):
                left, right = [list(map(int, args[side])) for side in ("left", "right")]
                count, *shared = map(int, expected_output(slug, args).split())
                self.assertEqual(count, len(shared))
                self.assertEqual(shared, sorted(shared))
                for value in set(left + right):
                    self.assertEqual(shared.count(value), min(left.count(value), right.count(value)))
                self.assertTrue(set(shared).issubset(set(left) & set(right)))
                self.assertEqual(expected_output(slug, args),
                                 expected_output(slug, {"left": args["right"], "right": args["left"]}))

    def test_intersection_rejects_malformed_arguments(self):
        slug = "sorted-multiset-intersection"
        for args in ({"left": ["1", "0"], "right": []},
                     {"left": [], "right": ["0"] * 65},
                     {"left": ["00"], "right": ["0"]},
                     {"left": [], "right": [False]},
                     {"left": [], "right": [], "extra": []}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                from individual_quality import render_harness
                render_harness(slug, args)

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

    def run_with_probe(self, mode):
        path, data = self.by_name["median-three-integers"]
        individual = {c["id"]: c["stdout"] for c in cases(path.stem, data, expected_output)}
        calls = []

        def execute(args, source):
            self.assertEqual(args, ["pinned"])
            ids = re.findall(r'print\("@scarp-property:(property_[0-9]+)"\);', source)
            calls.append(ids)
            if mode == "timeout" and ids == ["property_0003"]:
                raise TimeoutExpired("test compiler", 15)
            stdout = "".join("@scarp-property:" + case + "\n" + individual[case] for case in ids)
            if (mode != "success" and len(ids) > 1) or (mode == "isolated" and ids == ["property_0003"]):
                stdout += "wrong\n"
            return {"exit_code":0, "stdout":stdout, "stderr":""}

        output = io.StringIO()
        with redirect_stdout(output):
            report, = run_properties([(path, data)], expected_output, execute, ["pinned"])
        return calls, output.getvalue(), (path, data, report)

    def test_success_uses_only_batch_execution_and_original_report_shape(self):
        calls, output, fixture = self.run_with_probe("success")
        self.assertEqual(len(calls), len(fixture[2]["chunks"]))
        self.assertNotIn("isolated", output)
        self.assertEqual(fixture, self.fixture())

    def test_first_failed_chunk_probes_only_exact_members_once(self):
        calls, output, fixture = self.run_with_probe("isolated")
        reruns = [group[0] for group in calls if len(group) == 1]
        self.assertEqual(reruns, calls[0])
        self.assertEqual(len(reruns), CHUNK_SIZE)
        self.assertRegex(output, r"offset=0/property_0003 args_sha256=[0-9a-f]{64}: isolated mismatch \(stdout\)")
        self.assertNotIn("offset=12/", output)
        self.assertFalse(fixture[2]["chunks"][0]["passed"])
        with self.assertRaisesRegex(ValueError, "property execution mismatch"):
            verify_task(*fixture, expected_output)

    def test_batch_failure_is_not_reclassified_when_isolated_members_pass(self):
        _, output, fixture = self.run_with_probe("batch")
        self.assertIn("all 12 isolated cases passed; batch failure not reproduced in isolation", output)
        self.assertFalse(fixture[2]["chunks"][0]["passed"])

    def test_unavailable_probe_is_not_mislabeled_as_an_isolated_mismatch(self):
        _, output, fixture = self.run_with_probe("timeout")
        self.assertIn("isolated replay unavailable (TimeoutExpired)", output)
        self.assertIn("0 isolated failures, 1 replays unavailable", output)
        self.assertNotIn("not reproduced", output)
        self.assertFalse(fixture[2]["chunks"][0]["passed"])


if __name__ == "__main__":
    unittest.main()
