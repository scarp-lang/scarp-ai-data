"""Released Scarp spatial kernels and their indexed reverse contributions."""

from itertools import product

from combinatorics_corpus import dataset_cli
import release_corpus as release
from tensor_composition_corpus import literal, printed

DATA = release.ROOT / 'datasets/v008-spatial-adjoints.jsonl'
MAX_BYTES = 96 * 1024
SOURCES = {
    'docs/tensor-kernels.md': '0ffb4e08fa4417d8e4e903af0da17dad92958883',
    'tests/source_tensor_convolution_pooling.rs': 'cad36ca3f1d43fc61abb393921f4ec49ea052144',
}


def conv_width(n, kernel_count, stride, dilation, before, after):
    return max(0, 1 + (n + before + after - 1 - (kernel_count - 1) * dilation) // stride)


def routes(n, k, geometry):
    stride, dilation, before, after = geometry
    for out in range(conv_width(n,k,stride,dilation,before,after)):
        yield tuple((out*stride-before+tap*dilation,tap)
                    for tap in range(k) if 0 <= out*stride-before+tap*dilation < n)


def convolution(source, weights, geometry):
    return tuple(sum(source[i]*weights[j] for i,j in edge)
                 for edge in routes(len(source),len(weights),geometry))


def reverse(source, weights, geometry, upstream):
    dx,dk=[0]*len(source),[0]*len(weights)
    for edge,g in zip(routes(len(source),len(weights),geometry),upstream,strict=True):
        for i,j in edge:
            dx[i]+=g*weights[j]
            dk[j]+=g*source[i]
    return dx,dk


def windows(image, strides, pads):
    h,w=len(image),len(image[0])
    sy,sx=strides
    top,bottom,left,right=pads
    nh,nw=1+(h+top+bottom-2)//sy,1+(w+left+right-2)//sx
    result=[]
    for y,x in product(range(nh),range(nw)):
        coords=[(y*sy-top+dy,x*sx-left+dx) for dy,dx in product(range(2),repeat=2)]
        result.append([(i,j) for i,j in coords if 0<=i<h and 0<=j<w])
    return (nh,nw),result


def pool(image, strides, pads, upstream, maximum=False):
    shape,edges=windows(image,strides,pads)
    values=[]
    gradient=[[0]*len(image[0]) for _ in image]
    flat_g=[x for row in upstream for x in row]
    for edge,g in zip(edges,flat_g,strict=True):
        if maximum:
            # max keeps the first maximizer in row-major visitation order.
            i,j=max(edge,key=lambda item:image[item[0]][item[1]])
            values.append(image[i][j])
            gradient[i][j]+=g
        else:
            values.append(sum(image[i][j] for i,j in edge)/4)
            for i,j in edge:
                gradient[i][j]+=g/4
    return shape,values,gradient


def case(name,args,program,*output):
    return {'id':name,'arguments':args,'source':program,
            'expected':release.success(''.join(release.out(v) for v in output))}


def row(slug,title,contract,cases):
    item=release.record('spatial-adjoints-'+slug,'code_generation',title,contract,'advanced',[],cases)
    item['provenance']={
        'kind':'original_generated','oracle':'spatial_adjoint_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha} for path,sha in SOURCES.items()],
    }
    return item


def baseline_cases():
    fixtures=(
        ('spatial_batch_asymmetric_padding',((2,3,5,7,11,13),(-2,0,2,0,-2,0)),(2,3,-1),(1,1,2,0)),
        ('spatial_batch_stride_dilation',((1,2,3,4,5,6),(-3,-2,-1,0,1,2)),(1,3),(2,2,1,0)),
        ('spatial_batch_nonflipped_kernel',((1,4,7,10),(0,1,0,-1)),(7,-2),(1,1,0,1)),
        ('spatial_batch_zero_edge_contribution',((2,3,4),(-2,-3,-4)),(2,0,-3),(2,1,2,2)),
        ('spatial_batch_one_tap',((1,2,3),(3,2,1)),(-3,),(1,1,0,0)),
    )
    results=[]
    for name,batches,kernel,geometry in fixtures:
        shape=(len(batches),len(batches[0]))
        args=', '.join(map(str,geometry))
        program=f'bind x = {literal(shape,batches)};\nbind k = {literal((len(kernel),),kernel)};\nprint(tensor_conv1d(x,k,{args}));\n'
        output=tuple(convolution(signal,kernel,geometry) for signal in batches)
        results.append(case(name,{'batches':batches,'kernel':kernel,'geometry':geometry},program,
                            printed((shape[0],len(output[0])),output)))
    return results


def transpose_cases():
    fixtures=(
        ('spatial_reverse_asymmetric', (3,-2,4,7), (1,2), (1,1,1,0), (5,-1,3,2)),
        ('spatial_reverse_stride_edge',(2,3,5,7,11),(5,-7),(2,1,1,0),(1,2,3)),
        ('spatial_reverse_dilation_skips_indices',(5,3,2,-7,6,1),(1,-4),(2,2,1,0),(2,-3,5)),
        ('spatial_reverse_all_padding_rows',(7,),(-1,2),(1,1,2,2),(3,-7,5,11)),
        ('spatial_reverse_zero_upstream',(1,2,3,4),(1,2),(1,1,0,0),(0,0,0)),
    )
    results=[]
    for name,source,kernel,geometry,upstream in fixtures:
        args=', '.join(map(str,geometry))
        program=(f'bind x = {literal((len(source),),source)};\nbind k = {literal((len(kernel),),kernel)};\n'
                 f'bind g = {literal((len(upstream),),upstream)};\n'
                 f'bind grads = tensor_conv1d_backward(x,k,{args},g);\n'
                 f'print(grads[0]);\nprint(grads[1]);\n'
                 f'print(tensor_conv_transpose1d(g,k,{len(source)},{args}));\n')
        dx,dk=reverse(source,kernel,geometry,upstream)
        results.append(case(name,{'source':source,'kernel':kernel,'upstream':upstream,'geometry':geometry},
                            program,printed((len(dx),),dx),printed((len(dk),),dk),printed((len(dx),),dx)))
    return results


def pooling_cases(maximum):
    if maximum:
        fixtures=(
            ('spatial_max_first_row_major_tie',((8,8,0),(8,1,8),(0,8,8)),(1,1),(0,0,0,0),((1,2),(4,-7))),
            ('spatial_max_shared_center_accumulates',((0,1,2),(3,9,5),(6,7,8)),(1,1),(0,0,0,0),((3,-2),(5,9))),
            ('spatial_max_negative_window',((-2,-2,-7),(-5,-6,-8)),(1,1),(0,0,0,0),((4,6),)),
            ('spatial_max_nonoverlap_width_stride',((1,4,2,5),(3,4,2,5)),(1,2),(0,0,0,0),((-3,3),)),
            ('spatial_max_zero_gradient',((0,1),(6,9)),(1,1),(0,0,0,0),((0,),)),
        )
    else:
        fixtures=(
            ('spatial_avg_corner_keeps_denominator',((4,8),(12,16)),(1,1),(1,0,1,0),((1,2),(4,8))),
            ('spatial_avg_stride_holes',((2,4,6),(8,10,12),(14,16,18)),(2,1),(0,1,1,0),((4,4,4),(8,8,8))),
            ('spatial_avg_signed_axis',((-8,4,2),(3,-9,5)),(1,1),(0,0,0,1),((-4,4,8),)),
            ('spatial_avg_entirely_padded_border',((8,),),(1,1),(2,0,2,0),((4,8),(12,16))),
            ('spatial_avg_zero_upstream',((8,4),(2,6)),(1,1),(1,0,1,0),((0,0),(0,0))),
        )
    results=[]
    for name,image,strides,pads,upstream in fixtures:
        image_size=(len(image),len(image[0]))
        shape,values,gradient=pool(image,strides,pads,upstream,maximum=maximum)
        literal_parameters=(2,2,*strides) if maximum else (2,2,*strides,*pads)
        args=', '.join(map(str,literal_parameters))
        intrinsic='tensor_max_pool2d' if maximum else 'tensor_avg_pool2d'
        program=(f'bind image = {literal(image_size,image)};\nbind g = {literal(shape,upstream)};\n'
                 f'print({intrinsic}(image,{args}));\nprint({intrinsic}_backward(image,{args},g));\n')
        results.append(case(name,{'image':image,'stride':strides,'padding':pads,'upstream':upstream},
                            program,printed(shape,values),printed(image_size,gradient)))
    return results


def generate():
    return [
        row('strided-batch-correlation','Apply asymmetric padding, stride and dilation to a batch',
            'Apply 1D cross-correlation with the kernel in its input order. Each batch row '
            'uses the same kernel; geometry affects only the visible spatial dimension.',baseline_cases()),
        row('transpose-and-adjoint','Compare input pullback and transposed convolution',
            'Output gradients for source and kernel and independently compute the input '
            'gradient with transposed convolution using the original source extent.',transpose_cases()),
        row('fixed-padding-average','Keep the full window denominator with padded average pooling',
            'Outside samples contribute zero while the denominator stays four; accumulate '
            'the reversed contributions only into actual source coordinates.',pooling_cases(False)),
        row('first-tied-maximum','Route max-pool gradients to the first tied maximum',
            'Use row-major visitation order for ties. Sum all upstream contributions for '
            'positions winning several overlapping windows.',pooling_cases(True)),
    ]


def check(path):
    rows=generate()
    golden=release.bytes_for(rows)
    with path.open('rb') as stream:
        actual=stream.read(MAX_BYTES+1)
    if not 0<len(golden)<=MAX_BYTES or actual!=golden:
        raise ValueError('spatial-adjoint corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
