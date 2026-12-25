import re

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .templatetags import room_extras
from . import catalog, importer, night, room_settings
from .consumers import member_key
from .models import Member, Movie, Pick, Room, new_code
from .services import (
    franchises, list_rows, load_movies, notify, ranked_movies, rate_gap, rater_columns, rating_cards, rating_progress,
    safe_url,
)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def landing(request):
    return render(request, "landing.html")


@login_required
def create_room(request):
    if request.method == "POST":
        room = Room.objects.create(code=new_code(), host=request.user)
        return redirect("host_room", code=room.code)
    rooms = request.user.rooms.filter(closed_at__isnull=True)
    return render(request, "rooms/create.html", {"rooms": rooms})


def _host_room(request, code):
    return get_object_or_404(Room, code=code.upper(), host=request.user, closed_at__isnull=True)


@login_required
def host_room(request, code):
    room = _host_room(request, code)
    if room.phase != Room.LOBBY:
        return render(request, "rooms/host_draw.html", _host_stage(request, room))
    return render(request, "rooms/host.html", {
        "room": room, "movies": ranked_movies(room), "opts": room.options, "choices": room_settings.CHOICES,
        "franchises": franchises(room), "raters": rater_columns(room), **_people(request, room),
    })


@login_required
@require_GET
def host_movie_list(request, code):
    """The ranked list on its own, refetched when who's in the room changes."""
    room = _host_room(request, code)
    return render(request, "rooms/partials/movie_list.html", {"room": room, "movies": ranked_movies(room)})


def _people(request, room):
    members = list(room.members.select_related("rater", "room"))
    if room.options["missing"] == "ask":
        for m in members:  # "4/12" next to their name while they fill gaps
            cards = rating_cards(m)
            m.progress = rating_progress(cards) if cards else None
    return {
        "members": members,
        "join_url": request.build_absolute_uri(reverse("join_name", args=[room.code])),
    }


@login_required
@require_GET
def host_people(request, code):
    room = _host_room(request, code)
    return render(request, "rooms/partials/people_tv.html", {"room": room, **_people(request, room)})


@login_required
@require_POST
def remove_member(request, code, member_id):
    room = _host_room(request, code)
    room.members.filter(pk=member_id).delete()
    notify(room, "people")
    return render(request, "rooms/partials/people_tv.html", {"room": room, **_people(request, room)})


@login_required
@require_POST
def save_settings(request, code):
    """Auto-saved on every change in the settings panel; returns the re-ranked list."""
    room = _host_room(request, code)
    if room.phase != Room.LOBBY:
        return HttpResponse("The draw has started; settings are locked.", status=409)
    before = room.options["missing"]
    room.settings = room_settings.clean(request.POST, room.settings)
    room.save(update_fields=["settings"])
    if room.options["missing"] != before:
        notify(room, "settings")  # phones show or hide "rate what you haven't"
    return render(request, "rooms/partials/movie_list.html", {"room": room, "movies": ranked_movies(room)})


@login_required
@require_POST
def upload_movies(request, code):
    room = _host_room(request, code)
    if room.phase != Room.LOBBY:
        return HttpResponse("The draw has started; the movie list is locked.", status=409)
    upload = request.FILES.get("file")
    pasted = request.POST.get("pasted", "")
    report, error = None, ""
    try:
        if upload:
            if upload.size > MAX_UPLOAD_BYTES:
                raise importer.ImportError_("That file is over 5 MB.")
            result = importer.parse(upload.read(), upload.name)
            name = upload.name
        elif pasted.strip():
            result = importer.parse(pasted)
            name = "pasted rows"
        else:
            raise importer.ImportError_("Choose a file or paste some rows first.")
        load_movies(room, result, name)
        report = result
        notify(room, "movies")
    except importer.ImportError_ as exc:
        error = str(exc)
    return render(
        request,
        "rooms/partials/movie_panel.html",
        {"room": room, "movies": ranked_movies(room), "report": report, "error": error,
         "franchises": franchises(room), "raters": rater_columns(room), "refresh_franchises": report is not None},
    )


def _open_room(code):
    return get_object_or_404(Room, code=code.upper(), closed_at__isnull=True)


def _member(request, room):
    """This browser's Member in the room, or None."""
    member_id = request.session.get(member_key(room.id))
    return room.members.filter(pk=member_id).select_related("rater").first() if member_id else None


def join_room(request):
    """Step 1: the room code."""
    code, error = "", ""
    if request.method == "POST":
        code = re.sub(r"[^A-Za-z]", "", request.POST.get("code", "")).upper()
        if len(code) != 4:
            error = "Room codes are 4 letters."
        elif not Room.objects.filter(code=code, closed_at__isnull=True).exists():
            error = f"No open room with code {code}."
        else:
            return redirect("join_name", code=code)
    return render(request, "rooms/join.html", {"code": code, "error": error})


def join_name(request, code):
    """Step 2: a display name, and optionally which sheet column is theirs."""
    room = _open_room(code)
    if _member(request, room):
        return redirect("joiner_room", code=room.code)
    claimed = room.members.exclude(rater=None).values_list("rater_id", flat=True)
    open_raters = room.raters.exclude(pk__in=claimed)
    name, rater_id, error = "", "", ""
    if request.method == "POST":
        name = " ".join(request.POST.get("name", "").split())[: Member.NAME_MAX]
        rater_id = request.POST.get("rater", "")
        rater = open_raters.filter(pk=rater_id).first() if rater_id.isdigit() else None
        if rater_id and rater is None:
            error = "Someone already claimed that name. Pick another."
        elif not name and rater:
            name = rater.name[: Member.NAME_MAX]
        if not error and not name:
            error = "Type a name."
        if not error:
            try:
                with transaction.atomic():
                    member = Member.objects.create(room=room, name=name, rater=rater)
            except IntegrityError:
                error = f"Someone in the room is already called {name}." if not rater else \
                    "That name was just taken. Try again."
            else:
                request.session[member_key(room.id)] = member.pk
                notify(room, "people")
                return redirect("joiner_room", code=room.code)
    return render(request, "rooms/join_name.html", {
        "room": room, "raters": open_raters, "name": name, "rater_id": rater_id, "error": error,
    })


def _joiner_movies(room):
    return room.movies.all()  # sheet order: joiners don't see scores


def joiner_room(request, code):
    room = _open_room(code)
    member = _member(request, room)
    if member is None:
        return redirect("join_name", code=room.code)
    if room.phase != Room.LOBBY:
        return render(request, "rooms/joiner_draw.html", {
            **_stage(request, room, member=member), "members": room.members.all(),
        })
    return render(request, "rooms/joiner.html", {
        **_rate_context(room, member), "movies": _joiner_movies(room), "members": room.members.all(),
    })


@require_GET
def joiner_movie_list(request, code):
    room = _open_room(code)
    if _member(request, room) is None:
        return render(request, "rooms/partials/movie_list.html", {"room": room, "movies": [], "public": True})
    return render(request, "rooms/partials/movie_list.html",
                  {"room": room, "movies": _joiner_movies(room), "public": True})


@require_POST
def leave_room(request, code):
    room = _open_room(code)
    member = _member(request, room)
    if member:
        member.delete()
        notify(room, "people")
    request.session.pop(member_key(room.id), None)
    return redirect("landing")


def _rate_context(room, member):
    """Context for the joiner's "rate what you haven't" section, or hidden if not asked."""
    asked = room.options["missing"] == "ask"
    cards = rating_cards(member) if asked and member else None
    done, total = rating_progress(cards)
    return {"room": room, "member": member, "cards": cards, "done": done, "total": total, "scores": range(1, 11)}


@require_GET
def joiner_rate_section(request, code):
    room = _open_room(code)
    return render(request, "rooms/partials/rate_section.html", _rate_context(room, _member(request, room)))


@require_POST
def joiner_rate(request, code, movie_id):
    room = _open_room(code)
    member = _member(request, room)
    movie = get_object_or_404(room.movies, pk=movie_id)
    if member is None or room.options["missing"] != "ask" or not rate_gap(member, movie, request.POST.get("answer")):
        return HttpResponse(status=409)
    notify(room, "ratings")
    context = _rate_context(room, member)
    card = next(c for c in context["cards"] if c.pk == movie.pk)
    return render(request, "rooms/partials/rate_card.html", {**context, "c": card, "oob_progress": True})


# --- the draw ---------------------------------------------------------------

# When IN lands on the main screen after a decision (see tvHead in stage.js): the title slides
# down, "Has been voted " types out, a beat. Until then the new movie stays out of the lineup lists.
VERDICT_SLIDE_S, VERDICT_TYPE_S, VERDICT_BEAT_S = 1.08, 0.095, 0.75  # + 0.4s for IN to settle
# For this long after the decision the movie is still sent as joining, even once the estimate has
# passed: a main screen that hears of the result late still waits for its own IN to land.
JOINING_S = 60


def _lineup_hold(pick, now):
    """(movie id, seconds) for a just-passed pick joining the lineup lists, or (None, 0). The
    seconds are the estimate of when IN lands (0 once it should have); the page waits that long,
    and on the main screen also until IN has actually landed there."""
    if not pick or pick.status != Pick.PASSED or pick.added or not pick.decided_at:
        return None, 0
    since = (now - pick.decided_at).total_seconds()
    if since > JOINING_S:
        return None, 0
    lands = VERDICT_SLIDE_S + len(room_extras.verdict(pick)["lead"]) * VERDICT_TYPE_S + VERDICT_BEAT_S + 0.4
    return pick.movie_id, max(lands - since, 0)


def _stage(request, room, member=None, is_host=False):
    """Everything the stage shows: the current pick and its vote, or the final lineup."""
    pick = night.current_pick(room)
    if pick and night.resolve_due(pick):
        notify(room, "draw")  # a pitch ended or the deadline passed: everyone catches up
    real_now = now = timezone.now()
    if pick and pick.paused_at:
        now = pick.paused_at  # while paused, the countdowns show where they stopped
    opts = room.options
    ctx = {
        "room": room, "member": member, "is_host": is_host, "opts": opts, "pick": pick,
        "lineup": night.lineup(room), "minutes_left": night.minutes_left(room),
        "lineup_minutes": night.minutes_used(room),
        "stage_url": reverse("host_stage" if is_host else "joiner_stage", args=[room.code]),
        "vote_url": reverse("host_vote" if is_host else "joiner_vote", args=[room.code]),
        # stream mode: phones only get the title and the vote buttons
        "show_details": is_host or opts["show_on"] == "everyone",
    }
    if pick:
        yes, no = night.tally(pick)
        mine = next((v for v in yes + no if (v.member_id is None if member is None else v.member_id == member.pk)), None)
        ctx.update({
            "yes": yes, "no": no, "voted": len(yes) + len(no), "expected": night.expected_votes(pick),
            "my_vote": None if mine is None else mine.yes,
            "can_vote": pick.status == Pick.VOTING and night.can_vote(pick, None if is_host else member)
                        and (member is not None or is_host),
            "reveal_in": max((pick.reveal_at - now).total_seconds(), 0),
            "ends_in": max((night.deadline(pick) - now).total_seconds(), 0),
            "locking_in": pick.lockin_ends_at is not None,
            "pitching": pick.status == Pick.VOTING and pick.pitch_ends_at is not None,
            "pitch_name": pick.pitch_member.name if pick.pitch_member else "Someone",
            "my_pitch": bool(member and pick.pitch_member_id == member.pk),
            "pitch_key": f"pitch-{pick.pk}-{len(pick.pitchers)}",  # animates each pitch once
            "pitch_left": max((pick.pitch_ends_at - (pick.pitch_paused_at or real_now)).total_seconds(), 0)
                          if pick.pitch_ends_at else 0,
            "pitch_paused": bool(pick.pitch_ends_at and pick.pitch_paused_at),
            # the cycle is still to play: the real title starts hidden (Alpine shows it at the reveal)
            "hide_title": pick.status == Pick.VOTING and opts["cycle_animation"] and bool(pick.reel)
                          and pick.reveal_at > real_now,
            "nothing_left": is_host and night.nothing_left(room),
            "score": _score(room, pick.movie_id) if is_host else None,
            "can_pitch": bool(member and pick.status == Pick.VOTING and opts["pitch_seconds"]
                              and night.can_vote(pick, member) and member.pk not in pick.pitchers),
        })
    ctx["hold_id"], ctx["hold_for"] = _lineup_hold(pick, real_now)
    # The lineup's totals, and (while a movie waits to join) what they are until it does
    ctx["lineup_count"] = len(ctx["lineup"])
    ctx["lineup_minutes"] = sum(m.runtime_minutes or 0 for m in ctx["lineup"])
    held = next((m for m in ctx["lineup"] if m.pk == ctx["hold_id"]), None)
    if held:
        ctx["before"] = {"count": ctx["lineup_count"] - 1,
                         "minutes": ctx["lineup_minutes"] - (held.runtime_minutes or 0),
                         "left": ctx["minutes_left"] + (held.runtime_minutes or 0)}
    return ctx


def _score(room, movie_id):
    """A movie's score as the movie list shows it (dimmed there if under the minimum ratings)."""
    m = next((m for m in ranked_movies(room) if m.id == movie_id), None)
    return None if m is None else m.raw_score


def _host_stage(request, room, **extra):
    """The main screen's stage: the draw, plus who's in the room for its right bar."""
    return {**_stage(request, room, is_host=True), **_people(request, room), **extra}


def _stage_response(request, room, **kw):
    context = _host_stage(request, room) if kw.get("is_host") else _stage(request, room, **kw)
    return render(request, "rooms/partials/stage.html", context)


def _host_action(request, code, action):
    """Run a host action on the stage and answer with the updated stage (and any error)."""
    room = _host_room(request, code)
    error = ""
    try:
        action(room)
    except night.NotNow as exc:
        error = str(exc)
    room.refresh_from_db()
    return render(request, "rooms/partials/stage.html", _host_stage(request, room, error=error))


@login_required
@require_POST
def host_start(request, code):
    room = _host_room(request, code)
    try:
        night.start(room)
    except night.NotNow:
        pass
    notify(room, "phase")
    return redirect("host_room", code=room.code)


@login_required
@require_POST
def host_next(request, code):
    def act(room):
        night.draw_next(room)
        room.refresh_from_db()
        notify(room, "phase" if room.phase == Room.DONE else "draw")
    return _host_action(request, code, act)


@login_required
@require_POST
def host_end(request, code):
    room = _host_room(request, code)
    if request.headers.get("HX-Request"):  # the main screen: answer with the stage, so the end animates in place
        response = _host_action(request, code, night.end_night)
        notify(room, "phase")
        return response
    night.end_night(room)
    notify(room, "phase")
    return redirect("host_room", code=room.code)


@login_required
@require_POST
def host_override(request, code, action):
    def act(room):
        pick = night.current_pick(room)
        if pick is None:
            raise night.NotNow("Nothing has been drawn yet.")
        night.override(pick, action)
        room.refresh_from_db()
        notify(room, "phase" if room.phase == Room.DONE else "draw")
    return _host_action(request, code, act)


@login_required
@require_POST
def host_pause(request, code):
    """Pause the vote timer, or resume it if it's paused."""
    def act(room):
        pick = night.current_pick(room)
        if pick is None:
            raise night.NotNow("Nothing has been drawn yet.")
        night.resume(pick) if pick.paused_at else night.pause(pick)
        notify(room, "draw")
    return _host_action(request, code, act)


@login_required
@require_POST
def host_release(request, code):
    """The night's first draw, cycling on the main screen, lands (the host pressed space)."""
    def act(room):
        pick = night.current_pick(room)
        if pick is None:
            raise night.NotNow("Nothing has been drawn yet.")
        night.release(pick)
        notify(room, "draw")
    return _host_action(request, code, act)


@login_required
@require_POST
def host_pitch_pause(request, code):
    """Pause the pitch's countdown (the popup on the main screen), or carry it on."""
    def act(room):
        pick = night.current_pick(room)
        if pick is None:
            raise night.NotNow("No one is pitching.")
        night.pause_pitch(pick)
        notify(room, "draw")
    return _host_action(request, code, act)


@login_required
@require_GET
def host_stage(request, code):
    return _stage_response(request, _host_room(request, code), is_host=True)


@login_required
@require_POST
def host_vote(request, code):
    def act(room):
        pick = night.current_pick(room)
        if pick is None:
            raise night.NotNow("Nothing to vote on.")
        night.cast_vote(pick, None, request.POST.get("yes") == "1")
        notify(room, "draw")
    return _host_action(request, code, act)


@require_GET
def joiner_stage(request, code):
    room = _open_room(code)
    member = _member(request, room)
    if member is None:
        return HttpResponse(status=403)
    return _stage_response(request, room, member=member)


@require_POST
def joiner_pitch(request, code):
    """Stop the clock to pitch the movie to the room (or, with done=1, finish early)."""
    room = _open_room(code)
    member = _member(request, room)
    if member is None:
        return HttpResponse(status=403)
    pick = night.current_pick(room)
    error = ""
    try:
        if pick is None:
            raise night.NotNow("Nothing to pitch.")
        if request.POST.get("done"):
            night.end_pitch(pick, member)
        else:
            night.pitch(pick, member)
        notify(room, "draw")
    except night.NotNow as exc:
        error = str(exc)
    return render(request, "rooms/partials/stage.html", {**_stage(request, room, member=member), "error": error})


@require_POST
def joiner_vote(request, code):
    room = _open_room(code)
    member = _member(request, room)
    if member is None:
        return HttpResponse(status=403)
    pick = night.current_pick(room)
    error = ""
    try:
        if pick is None:
            raise night.NotNow("Nothing to vote on.")
        night.cast_vote(pick, member, request.POST.get("yes") == "1")
        notify(room, "draw")
    except night.NotNow as exc:
        error = str(exc)
    return render(request, "rooms/partials/stage.html", {**_stage(request, room, member=member), "error": error})


@require_GET
def room_phase(request, code):
    """{"phase": "lobby" | "drawing" | "done"}: pages check it after reconnecting."""
    from django.http import JsonResponse

    return JsonResponse({"phase": _open_room(code).phase})


@login_required
@require_GET
def host_download(request, code, kind):
    """The lineup or the full history as a CSV (opens in any spreadsheet)."""
    import csv

    room = _host_room(request, code)
    if kind not in ("lineup", "history", "list"):
        raise Http404
    rows = {"lineup": night.lineup_rows, "history": night.history_rows, "list": list_rows}[kind](room)
    stamp = timezone.localdate().isoformat()
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="movie-night-{room.code}-{stamp}-{kind}.csv"'
    response.write("\ufeff")  # so Excel reads it as UTF-8
    if rows:
        writer = csv.DictWriter(response, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return response


@login_required
@require_POST
def host_new_night(request, code):
    room = _host_room(request, code)
    night.new_night(room, keep_lineup=request.POST.get("keep_lineup") == "1")
    notify(room, "phase")
    return redirect("host_room", code=room.code)


@login_required
@require_POST
def close_room(request, code):
    """Close a room: its code can be handed out again and its pages stop working."""
    room = _host_room(request, code)
    room.closed_at = timezone.now()
    room.save(update_fields=["closed_at"])
    room.members.update(connections=0)
    notify(room, "people")  # open phones are sent back to the join screen
    return redirect("create_room")


# --- quick add / remove --------------------------------------------------------

def _lobby_room(request, code):
    room = _host_room(request, code)
    if room.phase != Room.LOBBY:
        raise PermissionDenied("The draw has started; the movie list is locked.")
    return room


@login_required
@require_GET
def quick_add(request, code):
    """The quick-add grid. Before the draw it adds to the movie list; once the draw has
    started it puts movies straight into the lineup, so the pool comes first."""
    room = _host_room(request, code)
    lineup_mode = room.phase != Room.LOBBY
    query = request.GET.get("q", "").strip()
    q = catalog.norm(query)
    own = catalog.library(room, query)
    pool = []
    if lineup_mode:
        taken = set(Pick.objects.filter(room=room, status__in=[Pick.PASSED, Pick.VOTING]).values_list("movie_id", flat=True))
        pool = [m for m in ranked_movies(room) if m.pk not in taken and q in catalog.norm(m.title)][:60]
    wiki, wiki_error = [], False
    if len(query) >= 3:
        try:
            wiki = catalog.search_wikipedia(query)
        except catalog.Unavailable:
            wiki_error = True
        on_list = {catalog.norm(t) for t in room.movies.values_list("title", flat=True)}
        own_titles = {catalog.norm(m.title) for m in own}
        wiki = [{**w, "note": ("on the list" if lineup_mode else "already on the list") if catalog.norm(w["title"]) in on_list else "",
                 "meta": " · ".join(filter(None, [w["year"], w["runtime"] and f"{w['runtime']} min"]))}
                for w in wiki if catalog.norm(w["title"]) not in own_titles]
    return render(request, "rooms/partials/quick_add_results.html", {
        "room": room, "query": query, "lineup_mode": lineup_mode, "pool": pool,
        "minutes_left": night.minutes_left(room) if lineup_mode else None,
        "removed": [m for m in own if m.room_id == room.id],
        "other": [m for m in own if m.room_id != room.id][:60], "wiki": wiki, "wiki_error": wiki_error,
    })


class _Refused(Exception):
    pass


def _quick_add_source(request, room, position):
    """The Movie a quick-add card stands for, on this room's list (created or put back)."""
    source_id = request.POST.get("movie_id")
    if source_id:
        source = get_object_or_404(Movie.all_objects, pk=source_id, room__host=request.user)
        if source.room_id == room.id:
            if source.removed:
                source.removed = False
                source.position = position
                source.save(update_fields=["removed", "position"])
            return source
        return Movie.objects.create(
            room=room, position=position, title=source.title, runtime_minutes=source.runtime_minutes,
            franchise=source.franchise, franchise_order=source.franchise_order,
            franchise_limit=source.franchise_limit, image=source.image, blurb=source.blurb)
    title = request.POST.get("title", "").strip()[:255]
    try:
        runtime = int(request.POST.get("runtime", ""))
    except ValueError:
        runtime = 0
    if not title or not 1 <= runtime <= 1000:
        raise _Refused("Give it a runtime in minutes first.")
    return Movie.objects.create(
        room=room, position=position, title=title, runtime_minutes=runtime,
        image=safe_url(request.POST.get("image")), blurb=request.POST.get("blurb", "")[:2000])


@login_required
@require_POST
def quick_add_movie(request, code):
    """Before the draw: put a movie on the list. During the draw or after it: put it straight
    into the lineup (it joins the list too, if it wasn't on it)."""
    room = _host_room(request, code)
    lineup_mode = room.phase != Room.LOBBY
    position = (Movie.all_objects.filter(room=room).aggregate(p=Max("position"))["p"] or 0) + 1
    try:
        with transaction.atomic():
            movie = _quick_add_source(request, room, position)
            if lineup_mode:
                night.add_to_lineup(room, movie)
    except (_Refused, night.NotNow) as exc:
        return HttpResponse(str(exc), status=422)  # shown on the card
    notify(room, "draw" if lineup_mode else "movies")
    response = render(request, "rooms/partials/quick_add_added.html", {
        "movie": movie, "room": room, "lineup_mode": lineup_mode, "franchises": franchises(room),
        "refresh_franchises": bool(movie.franchise) and not lineup_mode,
    })
    response["HX-Trigger"] = "room-draw" if lineup_mode else "room-movies"
    return response


@login_required
@require_POST
def remove_from_lineup(request, code, movie_id):
    def act(room):
        night.remove_from_lineup(room, movie_id)
        notify(room, "draw")
    return _host_action(request, code, act)


@login_required
@require_POST
def reorder_lineup(request, code):
    """The host dragged a lineup movie to a new place. order: the movie ids, top first."""
    def act(room):
        try:
            ids = [int(x) for x in request.POST.get("order", "").split(",") if x]
        except ValueError:
            raise night.NotNow("Couldn't read the new order.")
        night.reorder_lineup(room, ids)
        notify(room, "draw")
    return _host_action(request, code, act)


@login_required
@require_POST
def deselect_all(request, code):
    """In the lobby: unselect every movie."""
    room = _lobby_room(request, code)
    Pick.objects.filter(room=room).delete()
    notify(room, "movies")
    return render(request, "rooms/partials/movie_list.html", {"room": room, "movies": ranked_movies(room)})


@login_required
@require_POST
def preselect_movie(request, code, movie_id):
    """In the lobby: put a movie in the lineup before the show starts, or take it back out."""
    room = _lobby_room(request, code)
    movie = get_object_or_404(room.movies, pk=movie_id)
    error = ""
    try:
        night.toggle_preselect(room, movie)
    except night.NotNow as exc:
        error = str(exc)
    notify(room, "movies")
    return render(request, "rooms/partials/movie_list.html",
                  {"room": room, "movies": ranked_movies(room), "error": error})


@login_required
@require_POST
def remove_movie(request, code, movie_id):
    """Take a movie off the list. Its ratings are kept, so quick add can put it back. If it was
    preselected for the lineup, it comes out of that too."""
    room = _lobby_room(request, code)
    movie = get_object_or_404(room.movies, pk=movie_id)
    movie.removed = True
    movie.save(update_fields=["removed"])
    Pick.objects.filter(room=room, movie=movie).delete()
    notify(room, "movies")
    return render(request, "rooms/partials/movie_list.html", {"room": room, "movies": ranked_movies(room)})
