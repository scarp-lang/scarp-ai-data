"""Redirected and interactive input boundaries for released Scarp alpha.1."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from budget_boundary_corpus import report_header, replay, summarize
from evidence_bundle import read_json
import exec_corpus
import module_corpus
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-input-boundaries.jsonl'
MAX_BYTES = 64 * 1024
MAX_REPORT_BYTES = 256 * 1024
SOURCES = {
    'docs/program-input.md': '631634cedb1e26300b2b0402f88e0e6ed4f1514b',
    'tests/program_input.rs': '8f1cb1778ce05b0823e67275f9c896680ca57150',
}
INVENTORY_SOURCE = '''
repeat 3 as i {
    bind answered = try_read_line();
    bind text = answered[1];
    var ending = -1;
    if text_len(text) > 0 { ending = text_codepoint(text, text_len(text) - 1); }
    print(answered[0], text_len(text), text_bytes(text), ending);
}
'''
FALLBACK_SOURCE = '''
print(read_line_or("first-default"));
print(read_line_or("second-default"));
print(read_line_or("third-default"));
'''


def logical_lines(text):
    """Read LF-framed lines, stripping a single preceding CR only with LF."""
    fields = text.split('\n')
    result = [line.removesuffix('\r') for line in fields[:-1]]
    if fields[-1]:
        result.append(fields[-1])
    return result


def inventory(text):
    values = logical_lines(text)[:3]
    rows = [release.out(True,len(v),len(v.encode('utf-8')),ord(v[-1]) if v else -1) for v in values]
    return ''.join(rows + [release.out(False,0,0,-1)]*(3-len(rows)))


def fallbacks(text):
    values = logical_lines(text)
    defaults = ('first-default','second-default','third-default')
    return ''.join(release.out(values[i] if i < len(values) else defaults[i]) for i in range(3))


def fixture(name, program, stdin, *, output='', error=None, flags=(), interactive=False):
    command = ['exec','--diagnostic-format=json',*flags]
    if interactive:
        command.append('--interactive')
    command.extend(('--','main.srp'))
    return exec_corpus.case(name, {'main.srp':program}, command,
                           stdout=output, code=1 if error else 0,
                           stderr='json_code' if error else 'empty',token=error or '',stdin=stdin)


def inventory_cases():
    inputs = (
        ('input_eof_no_bytes',''), ('input_empty_lines_are_present','\n\r\n'),
        ('input_final_unterminated_is_present','घोसी'), ('input_bare_cr_retained','a\rb\r'),
        ('input_mixed_unicode_crlf','é🧪\r\n\0\nअ\r'),
        ('input_only_first_three','1\n2\n3\n4\n'),
    )
    return [fixture(name,INVENTORY_SOURCE,text,output=inventory(text)) for name,text in inputs]


def fallback_cases():
    inputs = (
        ('input_fallback_blank_not_eof','\n'),('input_fallback_single_final','located'),
        ('input_fallback_mixed_empty_and_text','\r\nनमस्ते\n'),
        ('input_fallback_zero_nul_content','0\r\n\0\n'),
        ('input_fallback_preserves_bare_cr','end\r'),
        ('input_fallback_at_immediate_eof',''),
    )
    return [fixture(name,FALLBACK_SOURCE,text,output=fallbacks(text)) for name,text in inputs]


def quota_cases():
    once = 'print("queued"); print(read_line_or("empty"));\n'
    twice = 'print("queued"); print(read_line_or("empty")); print(read_line_or("next"));\n'
    return [
        fixture('input_quota_exact_crlf',once,'é\r\n',flags=('--max-input-line-bytes','4'),output='queued\né\n'),
        fixture('input_quota_below_crlf',once,'é\r\n',flags=('--max-input-line-bytes','3'),error='E0058'),
        fixture('input_quota_exact_final_no_lf',once,'🧪',flags=('--max-input-line-bytes','4'),output='queued\n🧪\n'),
        fixture('input_quota_total_cannot_probe_eof',twice,'é\n',flags=('--max-input-bytes','3'),error='E0058'),
        fixture('input_quota_one_byte_left_can_probe',twice,'é\n',flags=('--max-input-bytes','4'),
                output='queued\né\nnext\n'),
        fixture('input_quota_eof_read_still_counts',twice,'',flags=('--max-input-reads','1'),error='E0058'),
        fixture('input_quota_two_eof_reads_fit',twice,'',flags=('--max-input-reads','2'),
                output='queued\nempty\nnext\n'),
    ]


def prompt_cases():
    groups = (
        ('input_prompt_true', 'input_boolean("Enabled: ")','true\r\n','Enabled: ',None,'true'),
        ('input_prompt_case_not_coerced','input_boolean("Enabled: ")','TRUE\n','Enabled: ','E0084',None),
        ('input_prompt_blank_not_boolean','input_boolean("Enabled: ")','\n','Enabled: ','E0084',None),
        ('input_prompt_unterminated_integer','input_integer("Count: ")','-17','Count: ',None,'-17'),
        ('input_prompt_no_numeric_trim','input_integer("Count: ")',' 8\n','Count: ','E0044',None),
        ('input_prompt_exact_decimal','input_decimal("Price ₹: ")','001.2500\n','Price ₹: ',None,'1.25'),
        ('input_prompt_decimal_rejects_float_exponent','input_decimal("Price ₹: ")','1e2\n','Price ₹: ','E0068',None),
        ('input_prompt_immediate_eof','input_bigint("Amount: ")','','Amount: ','E0055',None),
    )
    results=[]
    for label,expression,text,prompt,error,value in groups:
        source=f'print("buffered before input");\nbind result = {expression};\nprint(result);\n'
        output=prompt if error else prompt+'buffered before input\n'+value+'\n'
        results.append(fixture(label,source,text,output=output,error=error,interactive=True))
    return results


def record(slug,title,contract,cases):
    row=release.record('input-boundary-'+slug,'cli_workflow',title,contract,'advanced',[],cases)
    row['provenance']={
        'kind':'original_generated','oracle':'input_boundary_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':blob} for path,blob in SOURCES.items()],
    }
    return row


def generate():
    return [
        record('logical-lines','Distinguish empty input lines, a final unterminated line and EOF',
               'Use try_read_line to report independent presence, Unicode scalar count, raw payload bytes '
               'and final code point after stripping LF or CRLF.',inventory_cases()),
        record('fallback-eof-only','Use a fallback only for immediate EOF',
               'Retain blank lines, bare CR, NUL and Unicode content; EOF is not an empty line.',fallback_cases()),
        record('read-boundaries','Apply raw byte and selected read caps before committing output',
               'CR and LF bytes count; an exact final unterminated line can still succeed. '
               'Every selected EOF attempt uses one read allowance.',quota_cases()),
        record('prompt-transaction','Keep immediate prompts visible without committing buffered output on failure',
               'Type errors and EOF preserve the already flushed prompt but not other queued prints. '
               'Successful typed input follows exact declared grammars.',prompt_cases()),
    ]


def checked(path):
    rows=generate()
    golden=release.bytes_for(rows)
    with path.open('rb') as file:
        data=file.read(MAX_BYTES+1)
    if not 0<len(golden)<=MAX_BYTES or golden!=data:
        raise ValueError('input boundaries are not canonical generated content')
    return rows,release.sha(data)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('generate','check','validate','replay'))
    parser.add_argument('--input',type=Path,default=DATA)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    expected=(True,True) if args.action=='validate' else ((False,True) if args.action=='replay' else (False,False))
    if (args.archive is not None,args.report is not None)!=expected:
        parser.error('validate requires --archive and --report; replay accepts --report only')
    if args.action=='generate':
        with args.input.open('xb') as file:
            file.write(release.bytes_for(generate()))
    rows,digest=checked(args.input)
    if args.action=='validate':
        if args.report.exists() or args.report.is_symlink():
            raise FileExistsError(args.report)
        with TemporaryDirectory(prefix='scarp-input-boundary-') as workspace:
            binary,sha=module_corpus.prepare_compiler(args.archive,Path(workspace))
            results=exec_corpus.collect(rows,binary)
        output={**report_header(rows,digest,sha),**summarize(results)}
        with args.report.open('xb') as file:
            file.write((release.canonical({**output,'results':results})+'\n').encode())
    elif args.action=='replay':
        prior,report_sha=read_json(args.report,MAX_REPORT_BYTES)
        output={**replay(rows,digest,prior),'report_sha256':report_sha}
    else:
        output={**report_header(rows,digest,None),'compiler_execution':False}
    print(release.canonical(output))
    return 0 if output.get('all_passed',True) else 1


if __name__=='__main__':
    raise SystemExit(main())
