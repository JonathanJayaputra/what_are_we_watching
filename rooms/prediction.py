"""Fill in missing ratings from people with similar taste (user-based collaborative filtering).

ratings: {rater: {movie: value}}. Similarity between two people is the cosine of their
mean-centred ratings over the movies both rated (i.e. Pearson-style). A missing rating is
the person's own average plus the similarity-weighted deviations of people who did rate
that movie. Pure Python: sheets are ~100 movies x ~10 people.
"""
import math
import random

MIN_OVERLAP = 3  # fewer shared movies than this and two people aren't compared


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def similarity(a, b, mean_a, mean_b):
    shared = a.keys() & b.keys()
    if len(shared) < MIN_OVERLAP:
        return 0.0
    da = [a[m] - mean_a for m in shared]
    db = [b[m] - mean_b for m in shared]
    norm = math.sqrt(sum(x * x for x in da)) * math.sqrt(sum(y * y for y in db))
    if not norm:
        return 0.0
    return sum(x * y for x, y in zip(da, db)) / norm


def predict(ratings, movies, noise=0.0, seed=0, low=1.0, high=10.0):
    """Return {rater: {movie: predicted}} for every missing (rater, movie) pair.

    noise: standard deviation of random noise added to each prediction (0 = none).
    Falls back to the movie's average, then the person's average, when nobody similar rated it.
    """
    raters = [r for r in ratings if ratings[r]]
    means = {r: _mean(ratings[r].values()) for r in raters}
    movie_means = {m: _mean(ratings[r][m] for r in raters if m in ratings[r]) for m in movies}
    sims = {
        (u, v): similarity(ratings[u], ratings[v], means[u], means[v])
        for i, u in enumerate(raters) for v in raters[i + 1:]
    }
    rng = random.Random(seed)
    out = {}
    for u in raters:
        filled = {}
        for m in movies:
            if m in ratings[u]:
                continue
            num = den = 0.0
            for v in raters:
                if v == u or m not in ratings[v]:
                    continue
                s = sims.get((u, v), sims.get((v, u), 0.0))
                if s <= 0:
                    continue
                num += s * (ratings[v][m] - means[v])
                den += s
            if den:
                value = means[u] + num / den
            elif movie_means[m] is not None:
                value = movie_means[m]
            else:
                value = means[u]
            if noise:
                value += rng.gauss(0, noise)
            filled[m] = min(max(value, low), high)
        out[u] = filled
    return out
