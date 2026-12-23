"""Rules for which movies can be drawn next. The draw itself builds on this."""
from collections import Counter, defaultdict


def eligible(movies, picked, limits=None, series_in_order=True):
    """Movies that may be drawn next, given those already picked.

    movies: everything still in the pool (not picked, not discarded).
    picked: movies already in the lineup.
    limits: {franchise: most films to draw from it}.
    series_in_order: only offer the next unpicked film of each series. A franchise with a
    limit is exempt, so "any one Transformers" can be any of them; picked films from it
    are still watched in series order.
    """
    limits = limits or {}
    taken = Counter(m.franchise for m in picked if m.franchise)
    out = [m for m in movies
           if not m.franchise or m.franchise not in limits or taken[m.franchise] < limits[m.franchise]]
    if not series_in_order:
        return out

    # For unlimited series, only the lowest-numbered film left in the pool is offered.
    first = defaultdict(lambda: None)
    for m in movies:
        if m.franchise and m.franchise not in limits and m.franchise_order is not None:
            if first[m.franchise] is None or m.franchise_order < first[m.franchise]:
                first[m.franchise] = m.franchise_order
    return [m for m in out
            if not m.franchise or m.franchise in limits or m.franchise_order is None
            or m.franchise_order == first[m.franchise]]
