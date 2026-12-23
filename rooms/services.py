"""Room operations that touch the database: loading a parsed sheet, ranking movies."""
from collections import defaultdict

from django.db import transaction

from .importer import ParseResult
from .models import Movie, Rater, Rating, Room


def _safe_url(url):
    """Only http(s) links reach a page: blocks javascript: and similar."""
    url = (url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else ""


@transaction.atomic
def load_movies(room: Room, result: ParseResult, source_name=""):
    """Replace the room's movie list with a parsed upload."""
    room.movies.all().delete()
    room.raters.all().delete()
    room.source_name = source_name[:255]
    room.save(update_fields=["source_name"])

    raters = Rater.objects.bulk_create(
        Rater(room=room, name=name[:100], position=i) for i, name in enumerate(result.raters)
    )
    by_name = {r.name: r for r in raters}
    movies = Movie.objects.bulk_create(
        Movie(
            room=room,
            position=i,
            title=m.title[:255],
            runtime_minutes=m.runtime_minutes,
            franchise=m.franchise[:255],
            franchise_order=m.franchise_order if (m.franchise_order or 0) > 0 else None,
            image=_safe_url(m.image),
            blurb=m.blurb,
            trailer=_safe_url(m.trailer),
        )
        for i, m in enumerate(result.movies)
    )
    Rating.objects.bulk_create(
        Rating(movie=movie, rater=by_name[name[:100]], value=value)
        for movie, parsed in zip(movies, result.movies)
        for name, value in parsed.ratings.items()
    )


def ranked_movies(room: Room):
    """Movies with .score (mean rating, None if unrated), .votes and .rank, best first.

    Tied scores share a rank (1, 2, 2, 4), like the sheet. Unrated movies go last, unranked.
    """
    movies = list(room.movies.all())
    sums, counts = defaultdict(float), defaultdict(int)
    for movie_id, value in Rating.objects.filter(movie__room=room).values_list("movie_id", "value"):
        sums[movie_id] += value
        counts[movie_id] += 1
    for m in movies:
        m.votes = counts[m.id]
        m.score = round(sums[m.id] / counts[m.id], 2) if counts[m.id] else None
    movies.sort(key=lambda m: (m.score is None, -(m.score or 0), m.position))
    previous, rank = None, 0
    for i, m in enumerate(movies, start=1):
        if m.score is None:
            m.rank = None
            continue
        if m.score != previous:
            rank, previous = i, m.score
        m.rank = rank
    return movies
