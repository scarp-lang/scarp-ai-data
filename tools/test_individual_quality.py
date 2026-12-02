"""Regression tests for argument/harness binding and the quality gate."""
import copy
import json
import unittest
from check_individual_batch import check_all, DATA_DIR, read
from individual_quality import render_harness, validate_learning, mutations
from check_individual_lookup import check as check_first


class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = check_all()
        cls.first = read(DATA_DIR / "safe-list-index.json")

    def test_all_harnesses_reconstruct(self):
        for path, data in self.rows:
            for case in data["cases"]:
                with self.subTest(task=path.stem, case=case["id"]):
                    self.assertEqual(render_harness(path.stem, case["arguments"]), case["harness"])

    def test_input_type_and_domain_rejection(self):
        for slug, args in [
            ("safe-array-replace", {"xs":[1,2], "i":"0", "v":9}),
            ("safe-array-replace", {"xs":[1,2,3], "i":"-0", "v":9}),
            ("generic-map-lookup", {"k":"integer","v":"integer","xs":[[True,4]],"key":1}),
            ("generic-map-lookup", {"k":"string","v":"integer","xs":[["x",1],["x",2]],"key":"x"}),
            ("generic-option-default", {"type":"integer","present":False,"value":9,"fallback":1}),
            ("median-three-integers", {"values":["1","2","9223372036854775808"]}),
            ("normalize-rational", {"n":True,"d":2}),
            ("first-match-position", {"xs":[0]*65,"target":0}),
            ("exact-factorial", {"n":1.0}),
        ]:
            with self.subTest(slug=slug, args=args), self.assertRaises(ValueError):
                render_harness(slug, args)

    def test_same_expected_does_not_excuse_wrong_harness(self):
        for path, data in self.rows:
            case = data["cases"][0]
            self.assertNotEqual(render_harness(path.stem, case["arguments"]), 'print("constant");\n')

    def test_first_harness_tamper_rejected(self):
        first = copy.deepcopy(self.first)
        first["cases"][0]["harness"] = 'print("none");\n'
        with self.assertRaisesRegex(ValueError, "harness"):
            check_first(first)

    def test_learning_metadata_required(self):
        for _, data in self.rows:
            bad = copy.deepcopy(data)
            bad["learning"]["pitfalls"] = []
            with self.assertRaises(ValueError):
                validate_learning(bad)

    def test_every_task_has_behavioral_mutants(self):
        rows = [(DATA_DIR / "safe-list-index.json", self.first), *self.rows]
        for path, data in rows:
            examples = list(mutations(path.stem, data))
            self.assertTrue(examples)
            self.assertEqual(len(examples), len({x[0] for x in examples}))
            self.assertTrue(all(code != data["reference"] for _, _, code in examples))


if __name__ == "__main__":
    unittest.main()
