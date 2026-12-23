import re

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from . import importer, room_settings
from .consumers import member_key
from .models import Member, Room, new_code
from .services import (
    franchises, load_movies, notify, ranked_movies, rate_gap, rater_columns, rating_cards, rating_progress,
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
    return render(request, "rooms/partials/people.html", {"room": room, **_people(request, room)})


@login_required
@require_POST
def remove_member(request, code, member_id):
    room = _host_room(request, code)
    room.members.filter(pk=member_id).delete()
    notify(room, "people")
    return render(request, "rooms/partials/people.html", {"room": room, **_people(request, room)})


@login_required
@require_POST
def save_settings(request, code):
    """Auto-saved on every change in the settings panel; returns the re-ranked list."""
    room = _host_room(request, code)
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


@require_GET
def joiner_people(request, code):
    room = _open_room(code)
    member = _member(request, room)
    return render(request, "rooms/partials/joiner_people.html",
                  {"room": room, "member": member, "members": room.members.all() if member else []})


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
