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
    room.settings = {k: v for k, v in (room.settings or {}).items()
                     if k not in ("franchise_limits", "franchise_starts")}
    room.save(update_fields=["source_name", "settings"])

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
            franchise_limit=m.franchise_limit if (m.franchise_limit or 0) > 0 else None,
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


def franchises(room: Room):
    """[{name, count, sheet_limit, limit, from_start}] for each franchise, by first appearance.

    sheet_limit comes from the upload (the smallest one given, if rows disagree); limit is
    what applies: the host's setting if they changed it, else the sheet's. None = no limit.
    from_start: draw its films in order from the first. Until the host sets it, on for
    franchises without a sheet limit and off for those with one ("any one Transformers").
    """
    found = {}
    for name, limit in room.movies.exclude(franchise="").values_list("franchise", "franchise_limit"):
        f = found.setdefault(name, {"name": name, "count": 0, "sheet_limit": None})
        f["count"] += 1
        if limit and (f["sheet_limit"] is None or limit < f["sheet_limit"]):
            f["sheet_limit"] = limit
    chosen = (room.settings or {}).get("franchise_limits", {})
    starts = (room.settings or {}).get("franchise_starts", {})
    for f in found.values():
        f["limit"] = chosen[f["name"]] if f["name"] in chosen else f["sheet_limit"]
        f["from_start"] = starts[f["name"]] if f["name"] in starts else f["sheet_limit"] is None
    return list(found.values())


def franchise_limits(room: Room):
    """{franchise: limit} for franchises that have one."""
    return {f["name"]: f["limit"] for f in franchises(room) if f["limit"]}


def franchise_starts(room: Room):
    """Names of franchises drawn in order from their first film."""
    return {f["name"] for f in franchises(room) if f["from_start"]}
