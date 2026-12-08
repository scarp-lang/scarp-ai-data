"""Independent verification of strict merge counts and weighted interval events."""
from itertools import combinations_with_replacement, product

from check_individual_lookup import integer, require

INV = "strict-inversion-count"
PEAK = "exact-weighted-interval-peak"
TASKS = {INV: 13, PEAK: 16}
PROPERTY_CHUNK_SIZE = {INV: 2, PEAK: 2}
MIN, MAX = -(2**63), 2**63-1


def inversion_inputs(args):
    require(type(args) is dict and set(args) == {"values"}, "inversion argument fields")
    values = args["values"]
    require(type(values) is list and len(values) <= 65, "invalid inversion input list")
    return tuple(map(integer, values))


def peak_inputs(args):
    require(type(args) is dict and set(args) == {"intervals"}, "peak argument fields")
    rows = args["intervals"]
    require(type(rows) is list and len(rows) <= 25, "invalid interval list")
    require(all(type(row) is list and len(row) == 3 for row in rows), "invalid interval triple")
    return tuple(tuple(map(integer, row)) for row in rows)


def inversion_oracle(values):
    if len(values) > 64:
        return "error length\n"
    return f"ok {sum(a > b for i, a in enumerate(values) for b in values[i+1:])}\n"


def peak_oracle(rows):
    if len(rows) > 24:
        return "error length\n"
    if any(a > b for a,b,_ in rows):
        return "error inverted\n"
    cuts = sorted({v for a,b,_ in rows if a < b for v in (a,b)})
    if not cuts:
        return "none\n"
    # Probe doubled midpoints directly against the original intervals, with
    # no running sum, event cancellation or fixed-width subtraction.
    slabs = ((sum(w for a,b,w in rows if 2*a <= left+right < 2*b), -left)
             for left,right in zip(cuts,cuts[1:]))
    total, neg_left = max(slabs)
    return f"some {-neg_left} {total}\n"


def inv_args(values):
    return {"values": list(map(str, values))}


def peak_args(rows):
    return {"intervals": [list(map(str, row)) for row in rows]}


def expected_output(slug, args):
    if slug == INV:
        return inversion_oracle(inversion_inputs(args))
    if slug == PEAK:
        return peak_oracle(peak_inputs(args))
    raise ValueError(slug)


def render_harness(slug, args):
    if slug == INV:
        values = inversion_inputs(args)
        payload = ", ".join(map(str, values)) if values else "<integer>"
        show = 'case Ok(v) { print("ok", v); }'
        function = "strict_inversion_count"
    elif slug == PEAK:
        rows = peak_inputs(args)
        payload = ", ".join("(" + ", ".join(map(str, row)) + ")" for row in rows)
        payload = payload or "<tuple<integer, integer, integer>>"
        show = ('case Ok(v) { match on v { case None { print("none"); } '
                'case Some(p) { print("some", p[0], p[1]); } } }')
        function = "exact_interval_peak"
    else:
        raise ValueError(slug)
    return (f"bind original = [list: {payload}];\n"
            f"bind answer = {function}(original);\n"
            f"assert(original == [list: {payload}]);\n"
            'match on answer { case Err(e) { print("error", e); } '+show+' }\n')


def domains(slug):
    if slug == INV:
        for length in range(6):
            for seq in product((-1,0,1), repeat=length):
                yield inv_args(seq)
        # Non-powers-of-two leave both short right halves and unpaired runs.
        for length in (7,9,15,17,31,33,61,63,64):
            yield inv_args(tuple(range(length,0,-1)))
            yield inv_args(tuple((i*17) % 13 - 6 for i in range(length)))
            yield inv_args(tuple(MIN if i % 3 else MAX for i in range(length)))
        yield inv_args(tuple(range(65)))
    elif slug == PEAK:
        edges = tuple((a,b,w) for a,b in ((-2,-1),(-2,0),(-1,0),(-1,2),(0,2),(2,2))
                      for w in (-2,0,3))
        for size in range(3):
            for rows in combinations_with_replacement(edges,size):
                yield peak_args(rows)
        for a,b,c in product((-2,0,3),repeat=3):
            yield peak_args(((-2,0,a),(0,2,b),(-2,2,c)))
            yield peak_args(((-2,-1,a),(0,2,b),(-1,2,c)))
        for weight in (MIN,-1,0,1,MAX):
            yield peak_args(((MIN,0,weight),(0,MAX,weight),(MIN,MAX,weight)))
            yield peak_args(((0,1,weight),)*24)
        yield peak_args(((0,1,MAX),)*24+((2,1,0),))
    else:
        raise ValueError(slug)


MUTANTS = {
    INV: [
        ("includes_equal", "all_equal", "source[left] <= source[right]",
         "source[left] < source[right]"),
        ("undercounts_pairs", "reverse_four", "inversions += middle - left;",
         "inversions += 1;"),
        ("misses_partial_pass", "trailing_minimum", "while width < size",
         "while width * 2 <= size"),
    ],
    PEAK: [
        ("latest_tied_peak", "tie_at_touch", "total > best_total",
         "total >= best_total"),
        ("ignores_negative_peak", "only_negative", "(not found or total > best_total)",
         "(total > best_total)"),
        ("samples_outside_hull", "only_negative", "if i < list_len(events) and (not found or total > best_total)",
         "if not found or total > best_total"),
        ("samples_mid_batch", "simultaneous_spike",
         "while i < list_len(events) and events[i][0] == x", "if i < list_len(events) and events[i][0] == x"),
    ],
}
