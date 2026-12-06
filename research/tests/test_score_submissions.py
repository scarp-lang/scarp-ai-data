import io
import json
import sys
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import release_corpus as corpus
import score_submissions as score


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.input = self.directory / 'answers.jsonl'
        self.report = self.directory / 'score.json'
        self.tasks = score.scoreable(corpus.generate())
        self.task = 'scarp-v008-euclidean-phase'
        self.source = self.tasks[self.task]['reference']
        self.compiler = {
            'compiler': corpus.PIN, 'archive_sha256': corpus.TARGET['linux_x64']['sha256'],
            'binary_sha256': '3'*64, 'image': 'sha256:'+'4'*64,
        }

    def answers(self, *rows):
        self.input.write_text(''.join(json.dumps(row)+'\n' for row in rows), encoding='utf-8')

    def case_input(self):
        self.answers({'task_id': self.task, 'source': self.source})
        submissions, digest = score.read_submissions(self.input, self.tasks)
        return submissions, digest, score.plan_cases(submissions, self.tasks)

    def executor(self, planned, overrides=None):
        by_program = {program: {key:case['expected'][key] for key in ('exit_code','stdout','stderr')}
                      for cases in planned.values() for case,program in cases}
        by_program.update(overrides or {})

        def execute(image, args, stdin='', code=None):
            self.assertEqual(image, self.compiler['image'])
            if args == ['--version']:
                return {'exit_code':0,'stdout':'scarp 0.0.8-alpha.1\n','stderr':''}
            self.assertEqual(args, corpus.RUN_ARGS)
            self.assertEqual(stdin, '')
            if code == 'print(42);\n':
                return {'exit_code':0,'stdout':'42\n','stderr':''}
            return by_program[code]
        return Mock(side_effect=execute)

    def test_scores_every_case_and_never_runs_dataset_reference_implicitly(self):
        source = self.source + '// alternate source bytes'
        self.answers({'task_id':self.task,'source':source})
        submissions, _ = score.read_submissions(self.input,self.tasks)
        plan = score.plan_cases(submissions,self.tasks)
        self.assertTrue(all(program.startswith(source+'\n\n') for _,program in plan[self.task]))
        execute = self.executor(plan)
        report = score.evaluate(plan,submissions,self.compiler,execute)
        self.assertEqual(execute.call_count, 2+len(plan[self.task]))
        self.assertEqual(report['summary']['cases'], {'pass':len(plan[self.task])})
        self.assertTrue(report['summary']['all_submitted_passed'])
        self.assertEqual(report['results'][0]['source_sha256'],corpus.sha(source.encode()))

    def test_wrong_output_and_timeout_are_distinct_and_fail_whole_task(self):
        submissions, _, plan = self.case_input()
        first, second = (program for _,program in plan[self.task][:2])
        replacements = {
            first:{'exit_code':0,'stdout':'wrong\n','stderr':''},
            second:{'status':'infrastructure_error','reason':'container timeout'},
        }
        result = score.evaluate(plan,submissions,self.compiler,self.executor(plan,replacements))
        self.assertEqual(result['summary']['submissions'],{'infrastructure_error':1})
        self.assertEqual(result['summary']['cases']['fail'],1)
        self.assertEqual(result['summary']['cases']['infrastructure_error'],1)
        self.assertFalse(result['summary']['all_submitted_passed'])

    def test_partial_scoring_not_claimed_as_full_coverage(self):
        _, digest, plan = self.case_input()
        arguments = ['score_submissions.py',str(self.input),'--report',str(self.report)]
        with patch('sys.argv',arguments), patch.object(score,'build_image',return_value=self.compiler), \
                patch('sys.path',[str(score.ROOT),*sys.path]), \
                patch('scarp_data.runner.run',self.executor(plan)), redirect_stdout(io.StringIO()):
            self.assertEqual(score.main(),0)
        data = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertEqual(data['not_submitted'],sorted(self.tasks.keys()-{self.task}))
        self.assertEqual(data['submissions_sha256'],digest)
        self.assertIs(data['license_approval'],False)

    def test_preflight_rejects_missing_tasks_before_dns_or_execution(self):
        self.case_input()
        arguments = ['score_submissions.py',str(self.input),'--report',str(self.report),'--require-all']
        with patch('sys.argv',arguments), patch.object(score,'build_image') as build:
            with self.assertRaisesRegex(ValueError,'missing submissions'):
                score.main()
            build.assert_not_called()
        self.assertFalse(self.report.exists())

    def test_preflight_rejects_a_nonempty_destination_without_overwriting(self):
        self.report.write_text('existing',encoding='utf-8')
        arguments = ['score_submissions.py',str(self.input),'--report',str(self.report)]
        with patch('sys.argv',arguments), patch.object(score,'build_image') as build:
            with self.assertRaises(FileExistsError):
                score.main()
            build.assert_not_called()
        self.assertEqual(self.report.read_text(encoding='utf-8'),'existing')

    def test_rejects_duplicate_task_before_running(self):
        answer = {'task_id':self.task,'source':self.source}
        self.answers(answer,answer)
        with self.assertRaisesRegex(ValueError,'duplicate task'):
            score.read_submissions(self.input,self.tasks)

    def test_rejects_non_scoreable_unknown_and_malformed_submissions(self):
        invalid = [
            {'task_id':'scarp-v008-array-arity','source':'print(42);'},
            {'task_id':'does-not-exist','source':'print(42);'},
            {'task_id':self.task,'source':'\x00'},
            {'task_id':self.task,'source':' '},
            {'task_id':self.task,'source':42},
            {'task_id':self.task,'source':'é'*20000},
            {'task_id':self.task,'source':self.source,'expected':'ignored'},
            [self.task,self.source],
        ]
        for row in invalid:
            with self.subTest(row_type=type(row)), self.assertRaises(ValueError):
                self.answers(row)
                score.read_submissions(self.input,self.tasks)

    def test_rejects_duplicate_json_keys_and_oversized_batch(self):
        self.input.write_bytes(b'{"task_id":"a","task_id":"b","source":"out"}\n')
        with self.assertRaisesRegex(ValueError,'duplicate JSON key'):
            score.read_submissions(self.input,self.tasks)
        self.input.write_bytes(b' '* (score.MAX_SUBMISSION_BYTES+1))
        with self.assertRaisesRegex(ValueError,'submission size'):
            score.read_submissions(self.input,self.tasks)

    def test_wrong_compiler_attestation_never_runs_submission(self):
        submissions, _, plan = self.case_input()
        execute = self.executor(plan)
        metadata = {**self.compiler, 'archive_sha256':'0'*64}
        with self.assertRaises(ValueError):
            score.evaluate(plan,submissions,metadata,execute)
        execute.assert_not_called()
