"""Room operations that touch the database: loading a parsed sheet, ranking movies."""
from collections import defaultdict

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from .importer import ParseResult
from .prediction import predict
from .models import Member, Movie, Rater, Rating, Room


def group_name(room_id):
    """The channel-layer group every open page of a room listens on."""
    return f"room-{room_id}"


def notify(room: Room, event: str):
    """Tell every open page of the room that something changed ("people", "movies").

    Pages refetch what they show; nothing else travels over the socket.
    """
    layer = get_channel_layer()
    if layer is not None:
        async_to_sync(layer.group_send)(group_name(room.id), {"type": "room.event", "event": event})


def safe_url(url):
    """Only http(s) links reach a page: blocks javascript: and similar."""
    url = (url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else ""


@transaction.atomic
def load_movies(room: Room, result: ParseResult, source_name=""):
    """Replace the room's movie list with a parsed upload."""
    Movie.all_objects.filter(room=room).delete()
    room.raters.all().delete()
    room.source_name = source_name[:255]
    room.settings = {k: v for k, v in (room.settings or {}).items()
                     if k not in ("franchise_limits", "franchise_starts", "excluded_raters")}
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
            image=safe_url(m.image),
            blurb=m.blurb,
        )
        for i, m in enumerate(result.movies)
    )
    Rating.objects.bulk_create(
        Rating(movie=movie, rater=by_name[name[:100]], value=value)
        for movie, parsed in zip(movies, result.movies)
        for name, value in parsed.ratings.items()
    )
    # Rows marked selected go in the lineup from the start, in sheet order, as long as they fit
    from .night import NotNow, add_to_lineup
    for movie, parsed in zip(movies, result.movies):
        if parsed.selected:
            try:
                add_to_lineup(room, movie)
                result.selected.append(movie.title)
            except NotNow:
                result.not_selected.append(movie.title)


def list_rows(room: Room):
    """Rows for the movie list download: the list as a sheet that uploads straight back,
    ratings and all, with a "selected" column (yes for movies selected before the show)."""
    raters = list(room.raters.order_by("position"))
    values = defaultdict(dict)
    for r in Rating.objects.filter(movie__room=room, movie__removed=False):
        values[r.movie_id][r.rater_id] = r.value
    selected = set(room.picks.filter(status="passed").values_list("movie_id", flat=True))
    num = lambda v: "" if v is None else (int(v) if float(v).is_integer() else v)
    rows = []
    for m in room.movies.order_by("position"):
        row = {
            "movie": m.title, "runtime": m.runtime_minutes, "franchise": m.franchise,
            "franchise order": num(m.franchise_order), "franchise limit": num(m.franchise_limit),
            "image": m.image, "blurb": m.blurb,
        }
        row.update({r.name: num(values[m.pk].get(r.pk)) for r in raters})
        row["selected"] = "yes" if m.pk in selected else ""
        rows.append(row)
    return rows


NOISE_SD = 1.0  # rating points of randomness for "predict, with a bit of randomness"


def ranked_movies(room: Room):
    """Movies with .score, .votes (real ratings), .predicted and .rank, best first.

    Score is the mean of real ratings, plus predicted ones when the room's "missing ratings"
    setting predicts them. Tied scores share a rank (1, 2, 2, 4), like the sheet. Movies
    with no score go last, unranked. So do movies with fewer real ratings than the room's
    minimum (min_votes): their score is None (drawn as if unrated) and .raw_score keeps it to show.
    """
    movies = list(room.movies.all())
    ratings = defaultdict(dict)  # rater -> movie -> value
    for movie_id, rater_id, value in Rating.objects.filter(movie__room=room).values_list(
        "movie_id", "rater_id", "value"
    ):
        ratings[rater_id][movie_id] = value
    excluded = set((room.settings or {}).get("excluded_raters", []))
    if excluded:  # columns the host switched off: no ratings, no say in predictions
        ratings = defaultdict(dict, {r: v for r, v in ratings.items() if r not in excluded})
    if room.options["count_whom"] == "present":
        present = present_raters(room)
        if present:  # nobody here yet: count everyone rather than nothing
            ratings = defaultdict(dict, {r: v for r, v in ratings.items() if r in present})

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
        m.raw_score = round(sums[m.id] / n, 2) if n else None
        m.below_min = m.votes < room.options["min_votes"]
        m.score = None if m.below_min else m.raw_score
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
    from_start: draw its films in order from the first. Off until the host ticks it.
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
        f["from_start"] = starts.get(f["name"], False)
    return list(found.values())


def franchise_limits(room: Room):
    """{franchise: limit} for franchises that have one."""
    return {f["name"]: f["limit"] for f in franchises(room) if f["limit"]}


def franchise_starts(room: Room):
    """Names of franchises drawn in order from their first film."""
    return {f["name"] for f in franchises(room) if f["from_start"]}


def present_raters(room: Room):
    """Ids of sheet columns claimed by someone connected right now."""
    return set(
        Member.objects.online().filter(room=room, rater__isnull=False).values_list("rater_id", flat=True)
    )



def rater_columns(room: Room):
    """The sheet's ratings columns, each with .counted (False if the host switched it off)
    and .rated (how many movies it rates)."""
    from django.db.models import Count

    excluded = set((room.settings or {}).get("excluded_raters", []))
    raters = list(room.raters.annotate(rated=Count("ratings")))
    for r in raters:
        r.counted = r.pk not in excluded
    return raters


def rating_cards(member: Member):
    """The movies their claimed column is missing in the sheet, in sheet order, each with
    .given (their rating from the phone, or None), .skipped and .answered (either).
    None if they claimed no column."""
    if member.rater_id is None:
        return None
    room_ratings = {}
    in_sheet = set()
    for movie_id, value, from_room in Rating.objects.filter(rater_id=member.rater_id).values_list(
        "movie_id", "value", "from_room"
    ):
        if from_room:
            room_ratings[movie_id] = value
        else:
            in_sheet.add(movie_id)
    skipped = set(member.skipped or [])
    cards = []
    for movie in member.room.movies.exclude(pk__in=in_sheet):
        movie.given = room_ratings.get(movie.pk)
        movie.skipped = movie.pk in skipped and movie.given is None
        movie.answered = movie.given is not None or movie.skipped
        cards.append(movie)
    return cards


def rating_progress(cards):
    """(answered, total) for a list from rating_cards()."""
    if not cards:
        return 0, 0
    return sum(1 for c in cards if c.answered), len(cards)


def rate_gap(member: Member, movie: Movie, answer):
    """Save a phone answer for one of their gaps: 1..10, "skip" (haven't seen it) or "clear".

    Returns False if the movie isn't one of their gaps (the sheet already has their rating)."""
    rater = member.rater
    if rater is None or movie.room_id != member.room_id:
        return False
    if Rating.objects.filter(movie=movie, rater=rater, from_room=False).exists():
        return False  # never overwrite the sheet
    skipped = [m for m in (member.skipped or []) if m != movie.pk]
    if answer == "skip":
        Rating.objects.filter(movie=movie, rater=rater).delete()
        skipped.append(movie.pk)
    elif answer == "clear":
        Rating.objects.filter(movie=movie, rater=rater).delete()
    else:
        try:
            value = min(max(round(float(answer)), 1), 10)
        except (TypeError, ValueError):
            return False
        Rating.objects.update_or_create(movie=movie, rater=rater, defaults={"value": value, "from_room": True})
    if skipped != member.skipped:
        member.skipped = skipped
        member.save(update_fields=["skipped"])
    return True
