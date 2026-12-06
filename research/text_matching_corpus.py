"""Exact Unicode substring cases pinned to Scarp v0.0.8-alpha.1."""
from combinatorics_corpus import dataset_cli
from raw_text_migration_corpus import ordinary
import release_corpus as release


DATA = release.ROOT / 'datasets/v008-text-matching.jsonl'
MAX_BYTES = 48*1024
SOURCES = {
    'src/numeric/scalar_text.rs':'f8da758c329d6e679c7d210be2eb48de28bb4f53',
    'tests/unicode_codepoint_search.rs':'488798e3c24656cf1a9ee34ac0fe14d62bfa5aa6',
}


def starts(text,pattern):
    return [i for i in range(len(text)-len(pattern)+1)
            if text[i:i+len(pattern)]==pattern]


def selected(text,pattern):
    if not pattern:
        return starts(text,pattern)
    result=[]
    end=0
    for start in starts(text,pattern):
        if start>=end:
            result.append(start)
            end=start+len(pattern)
    return result


def summary(text,pattern):
    positions=starts(text,pattern)
    return (positions[0] if positions else -1,
            positions[-1] if positions else -1,
            len(selected(text,pattern)))


def replace(text,pattern,with_text):
    if not pattern:
        raise ValueError('replacement requires a nonempty search pattern')
    copy=[]
    last_end=0
    for i in selected(text,pattern):
        copy.extend((text[last_end:i],with_text))
        last_end=i+len(pattern)
    copy.append(text[last_end:])
    return ''.join(copy)


def record(name,title,contract,reference,examples,oracle):
    cases=[]
    for label,args in examples:
        expected=oracle(*args)
        invocation=f'{name}('+','.join(ordinary(arg) for arg in args)+')'
        if isinstance(expected,tuple):
            harness=f'bind values = {invocation};\n'
            harness+='print('+','.join(f'values[{i}]' for i in range(len(expected)))+');\n'
            stdout=release.out(*expected)
        else:
            harness=f'print({invocation});\n'
            stdout=release.out(expected)
        cases.append(release.case(label,{'arguments':args},harness,stdout))
    row=release.record('matching-'+name.replace('_','-'),'code_generation',title,
                       contract,'intermediate',[],cases,reference)
    row['provenance']={
        'kind':'original_generated','oracle':'text_matching_corpus:v1',
        'source_references':[{'url':release.SOURCE+name,'git_blob_sha':sha}
                             for name,sha in SOURCES.items()],
    }
    return row


def generate():
    return [
        record('search_summary','Separate first/last scalar index from non-overlap count',
               'Return first match index, last match index, and non-overlapping count. '
               'Indices count Unicode scalars. The last match may overlap the first; an absent '
               'pattern returns (-1,-1,0). A pattern is literal, never normalized.',
               '''pure funcra search_summary(text:string,pattern:string) -> tuple<integer,integer,integer> {
    return (text_find(text,pattern),text_rfind(text,pattern),text_count(text,pattern));
}''',[
                   ('ascii_overlap',('ababa','aba')),('emoji_overlap',('🌍🌍🌍','🌍🌍')),
                   ('mixed_width',('éब🧪ब🧪','ब🧪')),('longer',('é','éé')),
                   ('not_normalized',('café','e\u0301')),('linebreak',('a\r\nb\r\nb','\r\nb')),
               ],summary),
        record('literal_redact','Replace non-overlapping matches from left to right',
               'Replace exact nonempty matches by the given text. Do not match inside newly '
               'inserted replacement text and allow an empty replacement.',
               '''pure funcra literal_redact(text:string,pattern:string,label:string) -> string {
    return text_replace(text,pattern,label);
}''',[
                   ('overlap_once',('aaaaa','aa','X')),('replacement_contains_needle',('aba','a','aa')),
                   ('remove',('a🌍b🌍','🌍','')),('nul',('a\0ब\0a','\0','!')),
                   ('substitute_crlf',('a\r\nb\r\n','\r\n','|')),('no_match_octets',('भारत','🌍','x')),
               ],replace),
        record('empty_convention','Count zero-width boundaries by Unicode scalar',
               'Return first and last empty-string positions and the number of empty matches. '
               'The last position equals the scalar count and there is one extra terminal boundary.',
               '''pure funcra empty_convention(text:string) -> tuple<integer,integer,integer> {
    return (text_find(text,""),text_rfind(text,""),text_count(text,""));
}''',[
                   ('empty_text',('',)),('one_emoji',('🌍',)),('combining',('e\u0301',)),
                   ('cr_only',('\r',)),('crlf_two_scalars',('\r\n',)),('indic',('घोसी',)),
               ],lambda value:summary(value,'')),
        record('literal_flags','Distinguish occurrence, prefix and suffix',
               'Return three booleans for contains, starts-with and ends-with respectively. '
               'Empty matches are true for all three; no case folding or normalization occurs.',
               '''pure funcra literal_flags(text:string,pattern:string) -> tuple<boolean,boolean,boolean> {
    return (text_contains(text,pattern),text_starts_with(text,pattern),text_ends_with(text,pattern));
}''',[
                   ('interior_only',('x🧪x','🧪')),('at_both',('नम🌍नम','नम')),
                   ('suffix_only',('one/two','two')),('empty_flags',('ग','')),
                   ('prefix_only',('left right','left')),('case_sensitive',('OPEN','open')),
               ],lambda text,pattern:(bool(starts(text,pattern)),text.startswith(pattern),text.endswith(pattern))),
    ]


def check(path):
    rows=generate()
    expected=release.bytes_for(rows)
    with path.open('rb') as stream:
        actual=stream.read(MAX_BYTES+1)
    if not 0<len(expected)<=MAX_BYTES or actual!=expected:
        raise ValueError('text matching corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__=='__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
