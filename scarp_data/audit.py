"""Inspect corpus composition without confusing candidates with validated data."""
from collections import Counter, defaultdict
from .core import check_all, shape


def audit(records):
    check_all(records)
    if not records:
        raise ValueError('empty dataset')
    shapes = defaultdict(set)
    families = defaultdict(list)
    for row in records:
        shapes[shape(row['code'])].add(row['family'])
        families[row['family']].append(row)
    return {
        'records': len(records),
        'lexical_templates': len(shapes),
        'families': len(families),
        'splits': dict(Counter(r['split'] for r in records)),
        'difficulty': dict(Counter(r['difficulty'] for r in records)),
        'compiler_verified': 0,  # This command accepts candidate records only.
        'family_distribution': {k: {'records': len(v), 'split': v[0]['split'],
                                   'lexical_templates': len({shape(r['code']) for r in v})}
                                for k,v in sorted(families.items())},
        'shared_templates': sorted(sorted(v) for v in shapes.values() if len(v)>1),
    }
