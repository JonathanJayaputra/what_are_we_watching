import re

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import importer, room_settings
from .models import Room, new_code
from .services import franchises, load_movies, ranked_movies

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
        "franchises": franchises(room),
    })


@login_required
@require_POST
def save_settings(request, code):
    """Auto-saved on every change in the settings panel; returns the re-ranked list."""
    room = _host_room(request, code)
    room.settings = room_settings.clean(request.POST, room.settings)
    room.save(update_fields=["settings"])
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
    except importer.ImportError_ as exc:
        error = str(exc)
    return render(
        request,
        "rooms/partials/movie_panel.html",
        {"room": room, "movies": ranked_movies(room), "report": report, "error": error,
         "franchises": franchises(room), "refresh_franchises": report is not None},
    )


def join_room(request):
    code, error = "", ""
    if request.method == "POST":
        code = re.sub(r"[^A-Za-z]", "", request.POST.get("code", "")).upper()
        if len(code) != 4:
            error = "Room codes are 4 letters."
        elif not Room.objects.filter(code=code, closed_at__isnull=True).exists():
            error = f"No open room with code {code}."
        else:
            error = f"Room {code} found. Joining is coming next."  # joiner flow not built yet
    return render(request, "rooms/join.html", {"code": code, "error": error})
