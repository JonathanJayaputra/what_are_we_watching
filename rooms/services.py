"""Room operations that touch the database: loading a parsed sheet, ranking movies."""
from collections import defaultdict

from django.db import transaction

from .importer import ParseResult
from .prediction import predict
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


NOISE_SD = 1.0  # rating points of randomness for "predict, with a bit of randomness"


def ranked_movies(room: Room):
    """Movies with .score, .votes (real ratings), .predicted and .rank, best first.

    Score is the mean of real ratings, plus predicted ones when the room's "missing ratings"
    setting predicts them. Tied scores share a rank (1, 2, 2, 4), like the sheet. Movies
    with no score go last, unranked.
    """
    movies = list(room.movies.all())
    ratings = defaultdict(dict)  # rater -> movie -> value
    for movie_id, rater_id, value in Rating.objects.filter(movie__room=room).values_list(
        "movie_id", "rater_id", "value"
    ):
        ratings[rater_id][movie_id] = value

    mode = room.options["missing"]
    predicted = {}
    if mode in ("predict", "predict_noisy") and ratings:
        noise = NOISE_SD if mode == "predict_noisy" else 0.0
        predicted = predict(ratings, [m.id for m in movies], noise=noise, seed=room.id)

    sums, counts, guessed = defaultdict(float), defaultdict(int), defaultdict(int)
    for rater, by_movie in ratings.items():
        for movie_id, value in by_movie.items():
            sums[movie_id] += value
            counts[movie_id] += 1
    for rater, by_movie in predicted.items():
        for movie_id, value in by_movie.items():
            sums[movie_id] += value
            guessed[movie_id] += 1
    for m in movies:
        m.votes = counts[m.id]
        m.predicted = guessed[m.id]
        n = counts[m.id] + guessed[m.id]
        m.score = round(sums[m.id] / n, 2) if n else None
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
