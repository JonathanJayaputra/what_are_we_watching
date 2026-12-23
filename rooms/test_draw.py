import random
from collections import Counter
from types import SimpleNamespace

from rooms.draw import choose, fits


def film(title, score, rank, position, runtime=100):
    return SimpleNamespace(title=title, score=score, rank=rank, position=position, runtime_minutes=runtime)


MOVIES = [film("A", 9.0, 1, 0), film("B", 7.0, 2, 1), film("C", 3.0, 3, 2), film("D", None, None, 3)]


def counts(method, surprise, n=4000):
    rng = random.Random(1)
    return Counter(choose(MOVIES, method, surprise, rng).title for _ in range(n))


def test_best_is_deterministic_and_skips_unrated():
    assert choose(MOVIES, "best").title == "A"
    tie = [film("X", 8.0, 1, 5), film("Y", 8.0, 1, 2)]
    assert choose(tie, "best").title == "Y"  # sheet order breaks ties


def test_weighted_prefers_favourites_more_at_low_surprise():
    low, high = counts("weighted", 0.3), counts("weighted", 5.0)
    assert low["A"] > low["B"] > low["C"]
    assert low["A"] > high["A"]  # more surprise: favourites win less often
    assert high["C"] > low["C"]


def test_rank_and_random_cover_everything():
    assert counts("rank", 1.0)["A"] > counts("rank", 1.0)["C"]
    r = counts("random", 1.0)
    assert set(r) == {"A", "B", "C", "D"} and min(r.values()) > 800


def test_empty_and_fits():
    assert choose([], "weighted") is None
    long = film("Long", 9.0, 1, 0, runtime=200)
    assert [m.title for m in fits([long, MOVIES[1]], 150)] == ["B"]
