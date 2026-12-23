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


def fits(movies, minutes_left):
    """Movies short enough for the time that's left."""
    return [m for m in movies if m.runtime_minutes <= minutes_left]


def choose(movies, method="weighted", surprise=1.5, rng=None):
    """Pick one movie from `movies` (each with .score, may be None, and .rank).

    weighted: like the notebook's draw(): z-scored ratings divided by `surprise` (a
        temperature), plus Gumbel noise; the highest key wins. Low surprise sticks to
        favourites, high surprise is close to random.
    rank:     the same, on rank instead of score (gaps between scores don't matter).
    best:     the best score; ties go to sheet order.
    random:   every movie equally likely.
    Unrated movies count as average.
    """
    import math
    import random as _random

    rng = rng or _random.Random()
    if not movies:
        return None
    if method == "random":
        return rng.choice(movies)
    if method == "best":
        return min(movies, key=lambda m: (m.score is None, -(m.score or 0), m.position))

    if method == "rank":
        values = [-(m.rank or len(movies) + 1) for m in movies]
    else:
        scored = [m.score for m in movies if m.score is not None]
        mean = sum(scored) / len(scored) if scored else 0
        values = [m.score if m.score is not None else mean for m in movies]
    mean = sum(values) / len(values)
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) or 1
    temperature = max(surprise, 0.01)

    def gumbel():
        return -math.log(-math.log(rng.random() or 1e-12))

    keys = [((v - mean) / sd) / temperature + gumbel() for v in values]
    return movies[max(range(len(movies)), key=keys.__getitem__)]
