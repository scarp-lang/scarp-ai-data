"""Centered correlation versus angular similarity for published Scarp alpha.1."""

from decimal import Decimal, localcontext

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-scientific-correlation.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/pearson-correlation.md': '4a181f8b062f3dd48bbbcb92623e0ae297c79d32',
    'docs/cosine-similarity.md': '823a9744e83d1ed74bd93a963b937ec9438abe4b',
}
CHECK = '''
pure funcra close(value: float, center: float, tolerance: float) -> boolean {
    return value >= center - tolerance and value <= center + tolerance;
}
'''


def coefficients(left, right):
    """Use Decimal products to avoid ordinary binary64 overflow and underflow."""
    with localcontext() as context:
        context.prec = 160
        a = tuple(Decimal.from_float(float(x)) for x in left)
        b = tuple(Decimal.from_float(float(x)) for x in right)
        if len(a) < 2 or len(a) != len(b):
            raise ValueError('require equal nontrivial lengths')

        def angular(x,y):
            dot = sum(i*j for i,j in zip(x,y,strict=True))
            normx = sum(i*i for i in x).sqrt()
            normy = sum(i*i for i in y).sqrt()
            if not normx or not normy:
                raise ValueError('constant axis or zero norm')
            return dot / (normx*normy)

        def deviations(x):
            # Subtract the first sample before centering to preserve all
            # adjacent high-binade binary64 inputs in this independent model.
            relative = tuple(v-x[0] for v in x)
            mean = sum(relative)/len(relative)
            return tuple(v-mean for v in relative)

        return float(angular(deviations(a),deviations(b))),float(angular(a,b))


def vector(values):
    return '[' + ', '.join(repr(float(v)) for v in values) + ']'


def coeff_case(label, args, invocation, coefficients_):
    first,second=coefficients_
    harness=f'bind scores = {invocation};\n'
    for i,value in enumerate((first,second)):
        harness+=f'print(close(scores[{i}], {value!r}, 2e-12));\n'
    return release.case(label,args,harness,'true\ntrue\n')


def row(slug,title,contract,cases,reference):
    result=release.record('scientific-correlation-'+slug,'code_generation',title,contract,
                          'advanced',[],cases,CHECK+reference)
    result['provenance']={
        'kind':'original_generated','oracle':'scientific_correlation_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha} for path,sha in SOURCES.items()],
    }
    return result


def paired_cases():
    cases=[]
    samples = (
        ('correlation_affine_positive',(1,2,3),(11,12,13)),
        ('correlation_affine_negative_all_positive',(1,2,3),(13,12,11)),
        ('correlation_orthogonal_centered',(-1,0,1),(1,-2,1)),
        ('correlation_shifted_non_collinear',(3,2,7,4),(-4,2,3,8)),
        ('correlation_two_opposite_signed',(4,-6),(-3,10)),
        ('correlation_centered_trend_without_raw_direction',(2,4,6),(-8,-6,-4)),
    )
    for label,left,right in samples:
        cases.append(coeff_case(label,{'left':left,'right':right},f'profiles({vector(left)}, {vector(right)})',
                                coefficients(left,right)))
    return cases


def window_cases():
    cases=[]
    samples = (
        ('correlation_window_large_excluded_outliers',(1e80,1,2,3),1,(-1e60,80,19,23,27,1e40),2,3),
        ('correlation_window_independent_offsets',(0,2,4,7,-8),1,(5,6,-7,-5,-2),2,3),
        ('correlation_window_at_backing_end',(200,400,-1,3),2,(7,-8,1),1,2),
        ('correlation_window_negative_signals',(-9,-1,-5,10),0,(3,4,1,0,-100),1,3),
        ('correlation_window_orthogonal',(200,-1,0,1),1,(1,-2,1,900),0,3),
        ('correlation_window_full_right',(69,5,4,1,999),1,(2,6,9),0,3),
    )
    for label,left,left_start,right,right_start,n in samples:
        args={'left':left,'right':right,'left_start':left_start,'right_start':right_start,'length':n}
        call=f'window_profiles({vector(left)}, {vector(right)}, {left_start}, {right_start}, {n})'
        cases.append(coeff_case(label,args,call,coefficients(left[left_start:left_start+n],
                                                             right[right_start:right_start+n])))
    return cases


def scale_cases():
    cases=[]
    upper=float.fromhex('0x1.fffffffffffffp+1023')
    near=(1e308,1.0000000000000002e308,1.0000000000000004e308)
    tiny=float.fromhex('0x0.0000000000010p-1022')
    samples = (
        ('correlation_extreme_opposite_sign_recovery',(upper,0,-upper),(-2,0,2)),
        ('correlation_independent_axes_avoid_dot_overflow',(1e308,5e307,-5e307),
         (1e-300,-1e-300,2e-300)),
        ('correlation_subnormal_axis_keeps_direction',(tiny,2*tiny,-4*tiny),(-2,-4,8)),
        ('correlation_near_adjacent_high_values',near,(1,2,-3)),
        ('correlation_constant_offset_not_norm_change',(1.25e300,1.50e300,1.75e300),(-8,-7,-6)),
    )
    for label,left,right in samples:
        cases.append(coeff_case(label,{'left':left,'right':right},f'extreme_profiles({vector(left)}, {vector(right)})',
                                coefficients(left,right)))
    return cases


def classification_cases():
    cases=[]
    samples=(
        ('trend_direction_positive_after_centering',(1,2,3),(-8,-6,-4),0.75),
        ('trend_direction_negative_despite_positive_dot',(1,2,3),(13,12,11),0.8),
        ('trend_direction_uncorrelated',(-1,0,1),(1,-2,1),0.5),
        ('trend_direction_weak_by_threshold',(2,3,4),(0,7,1),0.5),
        ('trend_direction_inverse_large_offset',(-5,-2,1,7),(105,102,99,93),0.97),
        ('trend_direction_tilted_over_threshold',(1,2,4,7),(0,2,3,5),0.8),
    )
    for label,left,right,threshold in samples:
        correlation,_=coefficients(left,right)
        expected = 'rising' if correlation>=threshold else ('opposed' if correlation<=-threshold else 'unaligned')
        args={'left':left,'right':right,'threshold':threshold}
        expression=f'print(trend({vector(left)}, {vector(right)}, {threshold!r}));\n'
        cases.append(release.case(label,args,expression,release.out(expected)))
    return cases


def generate():
    return [
        row('paired-coefficients','Distinguish a centered trend from vector orientation',
            'Report the centered Pearson coefficient and uncentered cosine similarity. '
            'Uniform shifts can preserve the former without preserving the latter.',paired_cases(),'''
pure funcra profiles(left: vector, right: vector) -> tuple<float,float> {
    return (pearson_correlation(left,right),cosine_similarity(left,right));
}'''),
        row('paired-visible-windows','Pair only the visible coordinates of two sliced readings',
            'Apply each supplied start offset and compare exactly the requested visible length. '
            'Values outside either active window must not contribute.',window_cases(),'''
pure funcra window_profiles(left: vector, right: vector, left_start: integer, right_start: integer,
                            length: integer) -> tuple<float,float> {
    bind x = window(left,left_start,length);
    bind y = window(right,right_start,length);
    return (pearson_correlation(x,y),cosine_similarity(x,y));
}'''),
        row('extreme-numeric-scale','Compare independently scaled axes without uncentered intermediate overflow',
            'Measure the centered coefficient and angular similarity on widely different scales. '
            'Do not form large squared norms or multiply unscaled magnitudes.',
            scale_cases(),'''
pure funcra extreme_profiles(left: vector, right: vector) -> tuple<float,float> {
    bind aligned = pearson_correlation(left,right);
    bind angular = cosine_similarity(left,right);
    return (aligned,angular);
}'''),
        row('trend-threshold','Classify aligned and opposed centered trends with an explicit threshold',
            'Return rising when the Pearson score reaches the positive threshold, opposed when it '
            'reaches the negative threshold, and unaligned otherwise. Do not classify raw dot product.',
            classification_cases(),'''
pure funcra trend(left: vector, right: vector, threshold: float) -> string {
    bind coefficient = pearson_correlation(left,right);
    if coefficient >= threshold { return "rising"; }
    if coefficient <= -threshold { return "opposed"; }
    return "unaligned";
}'''),
    ]


def check(path):
    rows=generate()
    golden=release.bytes_for(rows)
    with path.open('rb') as stream:
        actual=stream.read(MAX_BYTES+1)
    if not 0<len(golden)<=MAX_BYTES or actual!=golden:
        raise ValueError('scientific correlation corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
