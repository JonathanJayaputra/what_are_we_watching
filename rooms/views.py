import re

from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def landing(request):
    return render(request, "landing.html")


@login_required
def create_room(request):
    # Placeholder until rooms exist: proves the login gate works.
    return render(request, "rooms/create.html")


def join_room(request):
    code, error = "", ""
    if request.method == "POST":
        code = re.sub(r"[^A-Za-z]", "", request.POST.get("code", "")).upper()
        if len(code) != 4:
            error = "Room codes are 4 letters."
        else:
            error = f"No open room with code {code}."  # rooms aren't built yet
    return render(request, "rooms/join.html", {"code": code, "error": error})
