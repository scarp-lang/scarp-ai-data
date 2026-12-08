"""Exact independent oracles for planar measure and ray-crossing semantics."""
from fractions import Fraction
from itertools import combinations, product

from check_individual_lookup import integer, require

RECT = "exact-rectangle-union"
POLYGON = "exact-polygon-point-location"
TASKS = {RECT: 14, POLYGON: 14}
PROPERTY_CHUNK_SIZE = {RECT: 3}
MINIMUM, MAXIMUM = -(2**63), 2**63 - 1


def tuples(raw, limit, width):
    require(type(raw) is list and len(raw) <= limit, "geometry collection size")
    result = []
    for row in raw:
        require(type(row) is list and len(row) == width, "geometry tuple shape")
        result.append(tuple(map(integer, row)))
    return result


def inputs(slug, arguments):
    keys = {"rectangles"} if slug == RECT else {"vertices", "point"}
    require(type(arguments) is dict and set(arguments) == keys,
            f"{slug}: unexpected argument fields")
    if slug == RECT:
        return (tuples(arguments["rectangles"], 6, 4),)
    point = arguments["point"]
    require(type(point) is list and len(point) == 2, "geometry point shape")
    return tuples(arguments["vertices"], 12, 2), *map(integer, point)


def rectangle_oracle(rectangles):
    if any(x0 > x1 or y0 > y1 for x0, y0, x1, y1 in rectangles):
        return "error inverted\n"
    # Inclusion/exclusion of exact intersection areas neither constructs
    # coordinate cells nor samples a point of those cells.
    area = 0
    for count in range(1, len(rectangles) + 1):
        for group in combinations(rectangles, count):
            width = min(box[2] for box in group) - max(box[0] for box in group)
            height = min(box[3] for box in group) - max(box[1] for box in group)
            if width > 0 and height > 0:
                area += width * height if count % 2 else -width * height
    return f"ok {area}\n"


def polygon_oracle(vertices, px, py):
    if len(vertices) < 3:
        return "error vertices\n"
    crossings = 0
    # Use a vertical ray and rational interpolation (the reference uses
    # a horizontal ray and integer orientations). A half-open x condition
    # counts a vertex once; a prior closed segment test detects boundary.
    for (x0, y0), (x1, y1) in zip(vertices, vertices[1:] + vertices[:1]):
        if x0 == x1:
            if px == x0 and min(y0, y1) <= py <= max(y0, y1):
                return "boundary\n"
            continue
        height = y0 + Fraction(px - x0, x1 - x0) * (y1 - y0)
        if min(x0, x1) <= px <= max(x0, x1) and height == py:
            return "boundary\n"
        if min(x0, x1) <= px < max(x0, x1) and height > py:
            crossings += 1
    return "inside\n" if crossings % 2 else "outside\n"


def expected_output(slug, arguments):
    oracle = rectangle_oracle if slug == RECT else polygon_oracle
    return oracle(*inputs(slug, arguments))


def literal_list(values, width):
    body = ", ".join("(" + ", ".join(map(str, value)) + ")" for value in values)
    if not body:
        body = "<tuple<" + ", ".join(["integer"] * width) + ">>"
    return f"[list: {body}]"


def render_harness(slug, arguments):
    values, *other = inputs(slug, arguments)
    if slug == RECT:
        literal = literal_list(values, 4)
        call = "exact_rectangle_union(original)"
        printer = 'case Ok(v) { print("ok", v); }'
    else:
        literal = literal_list(values, 2)
        px, py = other
        call = f"locate_polygon_point(original, {px}, {py})"
        printer = "case Ok(v) { print(v); }"
    return (f"bind original = {literal};\n"
            f"bind outcome = {call};\n"
            f"assert(original == {literal});\n"
            'match on outcome { case Err(e) { print("error", e); } '
            + printer + " }\n")


def rectangle_args(rectangles):
    return {"rectangles": [list(map(str, box)) for box in rectangles]}


def polygon_args(vertices, point):
    return {"vertices": [list(map(str, v)) for v in vertices], "point": list(map(str, point))}


def domains(slug):
    if slug == RECT:
        boxes = [(-3, -2, 0, 1), (-1, -3, 2, 0), (1, -1, 3, 2), (0, 0, 1, 1),
                 (-1, -1, 2, 2), (2, 0, 2, 3), (0, 0, 3, 0), (MINIMUM, -2, 1, 2)]
        yield rectangle_args(())
        for m in (1, 2):
            for run in product(boxes, repeat=m):
                yield rectangle_args(run)
        for picked in combinations(boxes, 3):
            yield rectangle_args(picked)
            yield rectangle_args(reversed(picked))
        yield rectangle_args(((MINIMUM, MINIMUM, MAXIMUM, MAXIMUM), (-1, -1, 1, 1)))
        yield rectangle_args(tuple((4*i, 4*i, 4*i+1, 4*i+1) for i in range(6)))
        for bad in ((1, 0, 0, 2), (0, 1, 3, 0)):
            yield rectangle_args((boxes[0], bad))
    elif slug == POLYGON:
        shapes = (
            ((0, 0), (3, 0), (0, 3)), ((0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)),
            ((0, 0), (3, 3), (0, 3), (3, 0)), ((0, 0), (3, 3), (1, 1)),
            ((0, 0), (3, 0), (3, 0), (3, 3), (0, 3)), ((0, 0), (3, 0), (3, 3), (0, 3)) * 2,
            ((-2, -2), (4, 1), (2, 4), (-1, 1)),
        )
        for vertices in shapes:
            for direction in (vertices, vertices[::-1]):
                for point in product(range(-1, 5), repeat=2):
                    yield polygon_args(direction, point)
        corners = ((MINIMUM, MINIMUM), (MAXIMUM, MINIMUM), (MAXIMUM, MAXIMUM), (MINIMUM, MAXIMUM))
        for point in ((MINIMUM, 0), (MAXIMUM, 0), (0, 0), (MAXIMUM-1, MAXIMUM-1)):
            yield polygon_args(corners, point)
        yield polygon_args((), (0, 0))
    else:
        raise ValueError(slug)


MUTANTS = {
    RECT: [
        ("replace_total", "disjoint", "area += width * height;", "area = width * height;"),
        ("cover_every_cell", "disjoint", "if union_covers(rectangles, xs[i - 1], ys[j - 1])",
         "if true"),
        ("ignore_inverted_x", "inverted_x", "box[0] > box[2] or box[1] > box[3]", "box[1] > box[3]"),
    ],
    POLYGON: [
        ("forget_closing_edge", "closing_boundary", "var previous = vertices[size - 1];",
         "var previous = vertices[0];"),
        ("never_clear_parity", "left_outside", "inside = not inside;", "inside = true;"),
        ("exclude_boundary_endpoints", "vertex", "return (a <= value and value <= b) or (b <= value and value <= a);",
         "return (a < value and value < b) or (b < value and value < a);"),
    ],
}
