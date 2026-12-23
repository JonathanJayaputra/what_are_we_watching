from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from rooms.importer import parse
from rooms.models import SERVER_BOOT, Member, Pick, Room
from rooms.services import load_movies

SHEET = "movie,runtime,Alice\nCoco,100,9\nUp,90,7\nShrek,90,6\n"


@pytest.fixture
def setup(client, django_user_model):
    host = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    room = Room.objects.create(code="ABCD", host=host, settings={
        "draw_method": "best", "cycle_animation": False, "show_on": "everyone", "time_hours": 3,
    })
    load_movies(room, parse(SHEET), "m.csv")
    phone = client.__class__()
    phone.post(reverse("join_name", args=[room.code]), {"name": "Sam"})
    Member.objects.update(connections=1, server_boot=SERVER_BOOT)  # as if their socket were open
    client.force_login(host)
    return room, client, phone


@pytest.mark.django_db
def test_a_whole_night(setup, monkeypatch):
    room, host, phone = setup
    sent = []
    monkeypatch.setattr("rooms.views.notify", lambda r, event: sent.append(event))

    html = host.get(reverse("host_room", args=[room.code])).content.decode()
    assert "start the draw" in html
    host.post(reverse("host_start", args=[room.code]))
    room.refresh_from_db()
    assert room.phase == Room.DRAWING and sent == ["phase"]
    assert host.post(reverse("upload_movies", args=[room.code]), {"pasted": SHEET}).status_code == 409

    html = phone.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert "Coco" in html and "0 of 2 voted" in html  # Sam + the host screen
    phone.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"})
    html = host.post(reverse("host_vote", args=[room.code]), {"yes": "1"}).content.decode()
    assert "locking in" in html

    # lock-in runs out: the next look at the stage decides it
    Pick.objects.update(lockin_ends_at=timezone.now() - timedelta(seconds=1))
    html = phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert "in the lineup" in html and "Sam" in html and "host" in html

    # 80 minutes left and everything else runs 90: the night ends
    html = host.post(reverse("host_next", args=[room.code])).content.decode()
    room.refresh_from_db()
    assert room.phase == Room.DONE and sent[-1] == "phase"
    assert "tonight&#x27;s lineup" in html or "tonight's lineup" in html
    assert "Coco" in phone.get(reverse("joiner_room", args=[room.code])).content.decode()


@pytest.mark.django_db
def test_late_joiner_waits_and_strangers_cannot_vote(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    late = phone.__class__()
    late.post(reverse("join_name", args=[room.code]), {"name": "Late"})
    html = late.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert "vote on the next one" in html
    html = late.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"}).content.decode()
    assert "joined after this movie was drawn" in html
    stranger = phone.__class__()
    assert stranger.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"}).status_code == 403


@pytest.mark.django_db
def test_end_the_night_early_and_skip(setup):
    room, host, phone = setup
    room.settings = {**room.settings, "time_hours": 10}
    room.save()
    host.post(reverse("host_start", args=[room.code]))
    html = host.post(reverse("host_override", args=["ABCD", "skip"])).content.decode()
    assert "Up" in html  # Coco skipped, next best drawn
    host.post(reverse("host_end", args=[room.code]))
    room.refresh_from_db()
    assert room.phase == Room.DONE
    assert list(Pick.objects.values_list("status", flat=True)) == ["skipped", "skipped"]


@pytest.mark.django_db
def test_phase_endpoint(setup):
    room, host, phone = setup
    assert phone.get(reverse("room_phase", args=["abcd"])).json() == {"phase": "lobby"}
    host.post(reverse("host_start", args=[room.code]))
    assert phone.get(reverse("room_phase", args=["ABCD"])).json() == {"phase": "drawing"}
    assert phone.get(reverse("room_phase", args=["ZZZZ"])).status_code == 404
