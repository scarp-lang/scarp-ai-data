import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest

import check_typed_pipelines as c


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.authored = c.explicit_cases()
        self.matrix = tuple(c.matrix_cases())

    def test_case_identity_and_argument_vectors_are_unique(self):
        cases = (*self.authored, *self.matrix)
        self.assertEqual(len(cases), len({(case.task, case.label) for case in cases}))
        self.assertEqual(len(cases), len({(case.task, case.arguments) for case in cases}))
        self.assertEqual({case.task for case in cases}, {"choice", "quote", "ticket"})
        self.assertTrue(all(any(case.task == task for case in self.matrix) for task in c.ORACLES))

    def test_authored_cases_independently_agree_with_oracles(self):
        for case in self.authored:
            with self.subTest(case=case.label):
                self.assertEqual(c.ORACLES[case.task](*case.arguments), case.expected)

    def test_matrix_covers_all_business_outcomes(self):
        statuses = {
            task: {case.expected[0] for case in self.matrix if case.task == task}
            for task in c.ORACLES
        }
        self.assertEqual(statuses, {
            "choice": {"fresh", "cached", "missing"},
            "quote": {"contract", "invalid", "selected", "absent"},
            "ticket": {"issued", "error"},
        })
        errors = {case.expected[-1] for case in self.matrix if case.expected[0] == "error"}
        self.assertEqual(errors, {"id", "label", "copies"})

    def test_harness_uses_exact_variants_and_literal_arguments(self):
        case = next(case for case in self.authored if case.label == "fresh-false-is-present")
        self.assertIn(
            "pipeline.choose(new option<boolean>::Some(false), new option<boolean>::Some(true), false)",
            c.render(case),
        )
        case = next(case for case in self.authored if case.label == "embedded-newline-preserved")
        self.assertIn('pipeline.issue(1, "a\\nb", 2)', c.render(case))
        self.assertEqual(c.expected_output(case), "begin\nissued\na\nb|a\nb\nend\n")

    def test_quotes_and_backslashes_are_escaped_once(self):
        self.assertEqual(c.literal('雨"\\'), '"雨\\"\\\\"')
        self.assertEqual(c.option("string", ""), 'new option<string>::Some("")')
        self.assertEqual(c.option("string", None), "new option<string>::None()")

    def test_every_mutation_has_a_unique_pinned_site_and_a_target_case(self):
        by_name = {case.label: case for case in self.authored}
        for mutation in c.MUTATIONS:
            with self.subTest(mutation=mutation.name):
                source = (c.SOURCES / mutation.module).read_text(encoding="utf-8")
                result = c.mutate(source, mutation)
                self.assertNotEqual(source, result)
                self.assertIn(mutation.rejection_case, by_name)
                with self.assertRaisesRegex(ValueError, "unique source site"):
                    c.mutate(source + source, mutation)
                with self.assertRaisesRegex(ValueError, "unique source site"):
                    c.mutate("", mutation)


class ObservationTests(unittest.TestCase):
    def test_success_requires_exact_output_exit_and_no_diagnostics(self):
        case = c.explicit_cases()[0]
        actual = c.expected_output(case).encode()
        for code, stdout, stderr, expected in (
            (0, actual, b"", True),
            (0, actual[:-1], b"", False),
            (0, actual, b"warning", False),
            (1, actual, b"", False),
        ):
            with self.subTest(code=code, stdout=stdout, stderr=stderr):
                result = CompletedProcess([], code, stdout, stderr)
                self.assertIs(c.matches(case, result, None, None), expected)

    def test_contract_must_refer_to_defining_file_and_callsite_with_byte_spans(self):
        case = next(case for case in c.explicit_cases() if case.expected == ("contract",))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry, library = root / "main.srp", root / "quote.srp"
            source = c.render(case).encode()
            call = b"pipeline.quote" + source.split(b"pipeline.quote")[1].split(b";")[0]
            entry.write_bytes(source)
            library.write_bytes("é\nneeds floor <= ceiling;\n".encode())
            location = {"path": str(library), "span": [3, 26]}
            position = source.index(call)
            related = {"location": {"path": str(entry), "span": [position, position + len(call)]}}
            diag = {"schema_version": 1, "span_encoding": "utf-8-bytes", "code": "E0026",
                    "primary": location, "related": [related]}

            def matches(stdout=b"", *, value=diag, extra=b""):
                stderr = json.dumps(value).encode() + b"\n" + extra
                result = CompletedProcess([], 1, stdout, stderr)
                return c.matches(case, result, root, entry)

            self.assertTrue(matches())
            self.assertFalse(matches(b"begin\n"))
            self.assertFalse(matches(value={**diag, "code": "E0008"}))
            self.assertFalse(matches(value={**diag, "primary": {**location, "span": [2, 25]}}))
            self.assertFalse(matches(value={**diag, "primary": {**location, "path": str(entry)}}))
            self.assertFalse(matches(value={**diag, "related": []}))
            self.assertFalse(matches(value={**diag, "related": [related, related]}))
            self.assertFalse(matches(extra=b"unexpected diagnostic\n"))


if __name__ == "__main__":
    unittest.main()
