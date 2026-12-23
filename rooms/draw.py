"""Rules for which movies can be drawn next. The draw itself builds on this."""
from collections import Counter


def eligible(movies, picked, limits=None, from_start=()):
    """Movies that may be drawn next, given those already picked.

    movies: everything still in the pool (not picked, not discarded).
    picked: movies already in the lineup.
    limits: {franchise: most films to draw from it}.
    from_start: franchises drawn in order from their first film: only the lowest-numbered
    one left in the pool is offered. Films with no franchise_order are always offered.
    """
    limits = limits or {}
    taken = Counter(m.franchise for m in picked if m.franchise)
    out = [m for m in movies
           if not m.franchise or m.franchise not in limits or taken[m.franchise] < limits[m.franchise]]

    first = {}
    for m in movies:
        if m.franchise in from_start and m.franchise_order is not None:
            first[m.franchise] = min(first.get(m.franchise, m.franchise_order), m.franchise_order)
    return [m for m in out
            if m.franchise not in from_start or m.franchise_order is None
            or m.franchise_order == first[m.franchise]]
