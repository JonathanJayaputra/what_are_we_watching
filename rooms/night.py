"""A night of drawing: the pool, the next pick, votes, deciding, overrides and the lineup.

Deadlines are resolved lazily: whoever touches a pick after its deadline (a vote, a page
asking for the stage when its countdown hits zero) decides it. No background worker.
"""
import random
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum, Max
from django.utils import timezone

from .draw import choose, eligible, fits
from .models import Member, Pick, Room, Vote
from .services import franchise_limits, franchise_starts, ranked_movies

CYCLE_SECONDS = 3.5  # length of the cycle animation; voting opens when it lands
# The night's first draw cycles on the main screen until the host presses space (release)
HOLD_FIRST_DRAW = True
HELD_FOR = timedelta(days=1)  # where a held draw's reveal waits meanwhile


class NotNow(Exception):
    """The action doesn't fit the room's current state (voting still open, room not drawing...)."""


# --- the pool ---------------------------------------------------------------

def minutes_used(room):
    return Pick.objects.filter(room=room, status=Pick.PASSED).aggregate(t=Sum("movie__runtime_minutes"))["t"] or 0


def minutes_left(room):
    return max(round(room.options["time_hours"] * 60) - minutes_used(room), 0)


def _unavailable_movie_ids(room):
    """Movies that can't be drawn again tonight: in the lineup, being voted on, skipped,
    or rejected and discarded."""
    picks = Pick.objects.filter(room=room).exclude(status=Pick.REJECTED, returned=True)
    return set(picks.values_list("movie_id", flat=True))


def candidates(room):
    """Movies the next draw can land on: still in the pool, short enough for the time left,
    and allowed by the franchise rules. Each has .score and .rank."""
    gone = _unavailable_movie_ids(room)
    movies = [m for m in ranked_movies(room) if m.pk not in gone]
    picked = [p.movie for p in Pick.objects.filter(room=room, status=Pick.PASSED).select_related("movie")]
    movies = eligible(movies, picked, franchise_limits(room), franchise_starts(room))
    return fits(movies, minutes_left(room))


# --- drawing ----------------------------------------------------------------

def current_pick(room):
    """The latest drawn movie (movies the host added by hand don't count)."""
    return Pick.objects.filter(room=room, added=False).select_related("movie").order_by("-number").first()


def _next_number(room):
    return (Pick.objects.filter(room=room).aggregate(n=Max("number"))["n"] or 0) + 1


@transaction.atomic
def start(room):
    room = Room.objects.select_for_update().get(pk=room.pk)
    if room.phase != Room.LOBBY:
        raise NotNow("The draw has already started.")
    if not room.movies.exists():
        raise NotNow("Load some movies first.")
    room.phase = Room.DRAWING
    room.save(update_fields=["phase"])
    return draw_next(room, hold=HOLD_FIRST_DRAW)


@transaction.atomic
def draw_next(room, rng=None, hold=False):
    """Draw the next movie, or end the night if nothing is left. Returns the Pick or None.
    hold: with the cycle animation on, it cycles until release() (the host pressing space)."""
    room = Room.objects.select_for_update().get(pk=room.pk)
    if room.phase != Room.DRAWING:
        raise NotNow("The room isn't drawing.")
    last = current_pick(room)
    if last and last.status == Pick.VOTING:
        raise NotNow("The current movie is still being voted on.")

    opts = room.options
    rng = rng or random.Random()
    pool = candidates(room)
    movie = choose(pool, opts["draw_method"], opts["surprise"], rng)
    if movie is None:
        room.phase = Room.DONE
        room.save(update_fields=["phase"])
        return None
    now = timezone.now()
    hold = hold and opts["cycle_animation"]
    reveal = now + (HELD_FOR if hold else timedelta(seconds=CYCLE_SECONDS if opts["cycle_animation"] else 0))
    return Pick.objects.create(
        room=room,
        movie=movie,
        number=_next_number(room),
        voters=list(Member.objects.online().filter(room=room).values_list("pk", flat=True)),
        host_votes=opts["show_on"] == "everyone",
        reveal_at=reveal,
        vote_ends_at=reveal + timedelta(seconds=opts["vote_seconds"]),
        reel=_reel(pool, movie, rng) if opts["cycle_animation"] else [],
        held=hold,
    )


@transaction.atomic
def release(pick, now=None):
    """A held draw stops cycling: it slows down and lands CYCLE_SECONDS from now, and the vote
    runs from there. Returns the pick."""
    now = now or timezone.now()
    pick = Pick.objects.select_for_update().select_related("room").get(pk=pick.pk)
    if not pick.held:
        raise NotNow("This draw isn't waiting.")
    pick.held = False
    pick.reveal_at = now + timedelta(seconds=CYCLE_SECONDS)
    pick.vote_ends_at = pick.reveal_at + timedelta(seconds=pick.room.options["vote_seconds"])
    pick.paused_at = None
    pick.save(update_fields=["held", "reveal_at", "vote_ends_at", "paused_at"])
    return pick


REEL_LENGTH = 14


def _reel(pool, movie, rng):
    """Other movies for the cycle animation to cut through before landing on the pick."""
    others = [m for m in pool if m.pk != movie.pk]
    rng.shuffle(others)
    return [{"title": m.title, "image": m.image} for m in others[:REEL_LENGTH]]


@transaction.atomic
def end_night(room):
    """Finish with the lineup as it is. A movie still being voted on is set aside."""
    room = Room.objects.select_for_update().get(pk=room.pk)
    pick = current_pick(room)
    if pick and pick.status == Pick.VOTING:
        _decide(pick, timezone.now(), status=Pick.SKIPPED, by_host=True)
    room.phase = Room.DONE
    room.save(update_fields=["phase"])


# --- voting -----------------------------------------------------------------

def expected_votes(pick):
    """How many votes would mean everyone has voted (removed members don't count)."""
    return Member.objects.filter(pk__in=pick.voters, room=pick.room_id).count() + int(pick.host_votes)


def can_vote(pick, member):
    """member is a Member, or None for the host screen."""
    return pick.host_votes if member is None else member.pk in pick.voters


@transaction.atomic
def cast_vote(pick, member, yes, now=None):
    now = now or timezone.now()
    pick = Pick.objects.select_for_update().get(pk=pick.pk)
    resolve_due(pick, now)
    if pick.status != Pick.VOTING:
        raise NotNow("Voting on this movie has closed.")
    if now < pick.reveal_at:
        raise NotNow("Voting hasn't opened yet.")
    if not can_vote(pick, member):
        raise NotNow("You joined after this movie was drawn. You can vote on the next one.")
    Vote.objects.update_or_create(pick=pick, member=member, defaults={"yes": bool(yes)})
    if pick.lockin_ends_at is None and pick.votes.count() >= expected_votes(pick):
        # Everyone has voted: the lock-in countdown starts. Changing a vote doesn't restart it.
        # While paused it starts from the pause, so resuming gives the full lock-in.
        pick.lockin_ends_at = (pick.paused_at or now) + timedelta(seconds=pick.room.options["lockin_seconds"])
        pick.save(update_fields=["lockin_ends_at"])
    resolve_due(pick, now)
    return pick


def deadline(pick):
    """When voting on this pick closes, as things stand."""
    return min(pick.vote_ends_at, pick.lockin_ends_at) if pick.lockin_ends_at else pick.vote_ends_at


def resolve_due(pick, now=None):
    """End a pitch whose time is up, then decide the pick if its timer or lock-in has run out.
    Returns True if anything changed."""
    now = now or timezone.now()
    ended = False
    if pick.status == Pick.VOTING and pick.pitch_ends_at and not pick.pitch_paused_at and now >= pick.pitch_ends_at:
        _restart_clock(pick, pick.pitch_ends_at)
        ended = True
    if pick.status != Pick.VOTING or pick.paused_at or now < deadline(pick):
        return ended
    _decide(pick, now)
    return True


def tally(pick):
    votes = list(pick.votes.select_related("member"))
    yes = [v for v in votes if v.yes]
    no = [v for v in votes if not v.yes]
    return yes, no


def passes(yes, no, options):
    """Yes / (Yes + No) >= threshold. Abstentions don't count; no votes fails; veto: any No fails."""
    total = yes + no
    if total == 0 or (options["veto"] and no):
        return False
    return yes / total >= options["pass_percent"] / 100


def _decide(pick, now, status=None, by_host=False):
    opts = pick.room.options
    if status is None:
        yes, no = tally(pick)
        status = Pick.PASSED if passes(len(yes), len(no), opts) else Pick.REJECTED
    pick.status = status
    pick.returned = status == Pick.REJECTED and opts["rejected"] == "return"
    pick.decided_at = now
    pick.decided_by_host = by_host
    # A pitch still going ends with the vote (the night ending, the host deciding)
    pick.pitch_ends_at = pick.pitch_member = pick.pitch_paused_at = None
    pick.save(update_fields=["status", "returned", "decided_at", "decided_by_host", "pitch_ends_at", "pitch_member",
                             "pitch_paused_at"])


# --- pausing ----------------------------------------------------------------

@transaction.atomic
def pause(pick, now=None):
    """Stop the clock on a vote. Votes still count; nothing closes until it resumes."""
    pick = Pick.objects.select_for_update().get(pk=pick.pk)
    resolve_due(pick, now)  # a pitch that's over ends first
    if pick.status != Pick.VOTING:
        raise NotNow("Only a vote in progress can be paused.")
    if pick.held or (now or timezone.now()) < pick.reveal_at:
        raise NotNow("Voting hasn't opened yet.")
    if pick.paused_at is None:
        pick.paused_at = now or timezone.now()
        pick.save(update_fields=["paused_at"])
    return pick


@transaction.atomic
def resume(pick, now=None):
    """Start the clock again: every deadline moves later by however long it was paused."""
    now = now or timezone.now()
    pick = Pick.objects.select_for_update().get(pk=pick.pk)
    if pick.paused_at is not None:
        _restart_clock(pick, now)
    return pick


def _restart_clock(pick, now):
    """Deadlines move later by the time stopped. After a pitch the lock-in (if everyone had
    voted) starts over in full, so people can change their minds after hearing it."""
    gap = now - pick.paused_at
    pick.vote_ends_at += gap
    if pick.reveal_at > pick.paused_at:
        pick.reveal_at += gap
    if pick.lockin_ends_at:
        if pick.pitch_ends_at:
            pick.lockin_ends_at = now + timedelta(seconds=pick.room.options["lockin_seconds"])
        else:
            pick.lockin_ends_at += gap
    pick.paused_at = pick.pitch_ends_at = pick.pitch_member = pick.pitch_paused_at = None
    pick.save(update_fields=["vote_ends_at", "reveal_at", "lockin_ends_at", "paused_at", "pitch_ends_at", "pitch_member",
                             "pitch_paused_at"])


@transaction.atomic
def pause_pitch(pick, now=None):
    """The host stops (or restarts) the pitch's own countdown. The vote clock stays stopped
    either way; a restarted pitch gets the time it had left."""
    now = now or timezone.now()
    pick = Pick.objects.select_for_update().select_related("room").get(pk=pick.pk)
    resolve_due(pick, now)
    if pick.status != Pick.VOTING or pick.pitch_ends_at is None:
        raise NotNow("No one is pitching.")
    if pick.pitch_paused_at:
        pick.pitch_ends_at += now - pick.pitch_paused_at
        pick.pitch_paused_at = None
    else:
        pick.pitch_paused_at = now
    pick.save(update_fields=["pitch_ends_at", "pitch_paused_at"])
    return pick


@transaction.atomic
def end_pitch(pick, member, now=None):
    """The person pitching is done early: the clock restarts now."""
    now = now or timezone.now()
    pick = Pick.objects.select_for_update().select_related("room").get(pk=pick.pk)
    resolve_due(pick, now)
    if pick.pitch_ends_at is None or member is None or pick.pitch_member_id != member.pk:
        raise NotNow("You're not pitching.")
    _restart_clock(pick, now)
    return pick


@transaction.atomic
def pitch(pick, member, now=None):
    """Someone pitches the movie: the clock stops for the pitch length, then restarts by
    itself. Once per person per movie, one pitch at a time; voting stays open meanwhile."""
    now = now or timezone.now()
    pick = Pick.objects.select_for_update().select_related("room").get(pk=pick.pk)
    resolve_due(pick, now)
    seconds = pick.room.options["pitch_seconds"]
    if not seconds:
        raise NotNow("Pitches are turned off.")
    if pick.status != Pick.VOTING:
        raise NotNow("Voting on this movie has closed.")
    if now < pick.reveal_at:
        raise NotNow("Voting hasn't opened yet.")
    if pick.pitch_ends_at:
        raise NotNow("Someone is pitching right now.")
    if pick.paused_at:
        raise NotNow("The host has paused the clock.")
    if member is None or not can_vote(pick, member):
        raise NotNow("Only people voting on this movie can pitch it.")
    if member.pk in pick.pitchers:
        raise NotNow("You've already pitched this one.")
    pick.paused_at = now
    pick.pitch_ends_at = now + timedelta(seconds=seconds)
    pick.pitch_member = member
    pick.pitchers = [*pick.pitchers, member.pk]
    pick.save(update_fields=["paused_at", "pitch_ends_at", "pitch_member", "pitchers"])
    return pick


# --- editing the lineup by hand ------------------------------------------------

@transaction.atomic
def add_to_lineup(room, movie, now=None):
    """The host puts a movie straight into the lineup (no draw, no vote), as long as it fits.
    Works in the lobby (preselecting, before the show starts), during the draw and after it."""
    room = Room.objects.select_for_update().get(pk=room.pk)
    if Pick.objects.filter(room=room, movie=movie, status=Pick.PASSED).exists():
        raise NotNow("Already in the lineup.")
    if Pick.objects.filter(room=room, movie=movie, status=Pick.VOTING).exists():
        raise NotNow("Being voted on right now.")
    left = minutes_left(room)
    if movie.runtime_minutes > left:
        raise NotNow(f"Doesn't fit: {left} min left.")
    now = now or timezone.now()
    return Pick.objects.create(
        room=room, movie=movie, number=_next_number(room), status=Pick.PASSED, added=True,
        reveal_at=now, vote_ends_at=now, decided_at=now, decided_by_host=True)


@transaction.atomic
def toggle_preselect(room, movie):
    """In the lobby: put a movie in the lineup before the show starts, or take it back out.
    Returns True if it's now in."""
    room = Room.objects.select_for_update().get(pk=room.pk)
    if room.phase != Room.LOBBY:
        raise NotNow("The show has started.")
    pick = Pick.objects.filter(room=room, movie=movie, status=Pick.PASSED).first()
    if pick:
        pick.delete()
        return False
    add_to_lineup(room, movie)
    return True


def nothing_left(room):
    """True when the draw is on, the latest movie has been decided and no movie could be drawn
    next (all used up, skipped, too long for the time left or ruled out by franchise limits)."""
    if room.phase != Room.DRAWING:
        return False
    pick = current_pick(room)
    return bool(pick and pick.status != Pick.VOTING and not candidates(room))


@transaction.atomic
def remove_from_lineup(room, movie_id, now=None):
    """Take a movie out of the lineup. A drawn one is set aside (not drawn again tonight);
    one the host added by hand is simply gone."""
    pick = Pick.objects.select_for_update().filter(room=room, movie_id=movie_id, status=Pick.PASSED).first()
    if pick is None:
        raise NotNow("That movie isn't in the lineup.")
    if pick.added:
        pick.delete()
    else:
        _decide(pick, now or timezone.now(), status=Pick.SKIPPED, by_host=True)


@transaction.atomic
def reorder_lineup(room, movie_ids):
    """The host dragged the lineup into a new order: movie_ids is the whole lineup, top first."""
    picks = {p.movie_id: p for p in Pick.objects.select_for_update().filter(room=room, status=Pick.PASSED)}
    if sorted(movie_ids) != sorted(picks):
        raise NotNow("The lineup changed while you were dragging. Try again.")
    for i, movie_id in enumerate(movie_ids):
        picks[movie_id].position = i
    Pick.objects.bulk_update(picks.values(), ["position"])


# --- host overrides ---------------------------------------------------------

OVERRIDES = {"accept": Pick.PASSED, "reject": Pick.REJECTED, "skip": Pick.SKIPPED}


@transaction.atomic
def override(pick, action):
    """Force accept / force reject / skip (set aside, then draw again). Works while voting,
    and accept/reject can also flip a decided result. Returns the next Pick when skipping."""
    if action not in OVERRIDES:
        raise NotNow("Unknown action.")
    pick = Pick.objects.select_for_update().get(pk=pick.pk)
    latest = current_pick(pick.room)
    if latest is None or latest.pk != pick.pk:
        raise NotNow("Only the latest movie can be changed.")
    if action == "skip" and pick.status != Pick.VOTING:
        raise NotNow("Only a movie still being voted on can be skipped.")
    if action == "accept" and pick.status != Pick.PASSED:
        used = minutes_used(pick.room)
        if used + pick.movie.runtime_minutes > round(pick.room.options["time_hours"] * 60):
            raise NotNow("That would run past the time available.")
    _decide(pick, timezone.now(), status=OVERRIDES[action], by_host=True)
    return draw_next(pick.room) if action == "skip" else None


# --- the lineup -------------------------------------------------------------

def lineup(room):
    """Movies in the lineup, in watch order: draw order, except that with "watch picked
    films in series order" each series' films are put in order within the slots they hold. Once the host has
    dragged the lineup into an order, that order wins, and movies that join later go last."""
    picks = list(Pick.objects.filter(room=room, status=Pick.PASSED).select_related("movie"))
    if any(p.position is not None for p in picks):
        picks.sort(key=lambda p: (p.position is None, p.position or 0, p.number))
        return [p.movie for p in picks]
    movies = [p.movie for p in picks]
    if not room.options["series_in_order"]:
        return movies
    slots = {}
    for i, m in enumerate(movies):
        if m.franchise and m.franchise_order is not None:
            slots.setdefault(m.franchise, []).append(i)
    out = list(movies)
    for franchise, indexes in slots.items():
        films = sorted((movies[i] for i in indexes), key=lambda m: m.franchise_order)
        for i, film in zip(indexes, films):
            out[i] = film
    return out


# --- after the night ----------------------------------------------------------

RESULT_LABELS = {
    Pick.PASSED: "in the lineup", Pick.SKIPPED: "skipped", Pick.VOTING: "still voting",
}


def lineup_rows(room):
    """Rows for the lineup download: position, title, runtime, when it starts (from the
    start of the marathon), franchise."""
    rows, offset = [], 0
    for i, m in enumerate(lineup(room), 1):
        h, mins = divmod(offset, 60)
        rows.append({
            "#": i, "movie": m.title, "runtime (min)": m.runtime_minutes, "starts after": f"{h}:{mins:02d}",
            "franchise": m.franchise + (f" #{m.franchise_order}" if m.franchise and m.franchise_order else ""),
        })
        offset += m.runtime_minutes
    return rows


def history_rows(room):
    """Rows for the history download: every draw, its result and the votes. With a secret
    ballot only the counts are kept."""
    secret = room.options["secret_ballot"]
    rows = []
    for pick in Pick.objects.filter(room=room).select_related("movie").prefetch_related("votes__member"):
        yes, no = tally(pick)
        result = "added by the host" if pick.added else RESULT_LABELS.get(pick.status) or ("rejected, back in the pool" if pick.returned else "rejected")
        names = lambda votes: ", ".join(v.member.name if v.member else "host" for v in votes)
        rows.append({
            "draw": pick.number, "movie": pick.movie.title, "runtime (min)": pick.movie.runtime_minutes,
            "result": result, "decided by": "host" if pick.decided_by_host else "vote",
            "yes": len(yes), "no": len(no),
            "voted yes": "" if secret else names(yes), "voted no": "" if secret else names(no),
            "drawn at": timezone.localtime(pick.created_at).strftime("%Y-%m-%d %H:%M"),
        })
    return rows


@transaction.atomic
def new_night(room, keep_lineup=False):
    """Back to the lobby with the same movie list and people; tonight's draws are cleared. With
    keep_lineup, tonight's lineup stays, preselected for the next show, in its watch order."""
    room = Room.objects.select_for_update().get(pk=room.pk)
    keep = lineup(room) if keep_lineup else []
    Pick.objects.filter(room=room).delete()
    now = timezone.now()
    Pick.objects.bulk_create([
        Pick(room=room, movie=m, number=i, status=Pick.PASSED, added=True,
             reveal_at=now, vote_ends_at=now, decided_at=now, decided_by_host=True)
        for i, m in enumerate(keep, 1)])
    room.phase = Room.LOBBY
    room.save(update_fields=["phase"])
