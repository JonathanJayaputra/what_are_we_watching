import pytest
from django.urls import reverse

from rooms.importer import parse
from rooms.models import Member, Rating, Room
from rooms.services import load_movies, ranked_movies, rate_gap, rating_cards, rating_progress

# Alice is missing Up and Shrek; Bob has everything.
SHEET = "movie,runtime,Alice,Bob\nCoco,105,9,2\nUp,96,,10\nShrek,90,,6\n"


@pytest.fixture
def room(django_user_model):
    host = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    room = Room.objects.create(code="ABCD", host=host, settings={"missing": "ask"})
    load_movies(room, parse(SHEET), "m.csv")
    return room


@pytest.fixture
def alice(client, room):
    client.post(reverse("join_name", args=[room.code]), {"rater": room.raters.get(name="Alice").pk})
    return Member.objects.get(name="Alice")


def rate(client, room, title, answer):
    movie = room.movies.get(title=title)
    return client.post(reverse("joiner_rate", args=[room.code, movie.pk]), {"answer": answer})


@pytest.mark.django_db
def test_cards_are_the_gaps_in_their_column(alice):
    cards = rating_cards(alice)
    assert [c.title for c in cards] == ["Up", "Shrek"]
    assert rating_progress(cards) == (0, 2)


@pytest.mark.django_db
def test_rating_on_the_phone_counts(client, room, alice):
    html = client.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert "rate what you haven" in html and "0 of 2 done" in html and "Coco" in html

    response = rate(client, room, "Up", "8")
    html = response.content.decode()
    assert response.status_code == 200 and 'id="rate-progress"' in html and "1 of 2 done" in html
    assert Rating.objects.get(rater__name="Alice", movie__title="Up").from_room
    assert {m.title: m.score for m in ranked_movies(room)}["Up"] == 9.0  # (8 + 10) / 2

    rate(client, room, "Shrek", "skip")
    alice.refresh_from_db()
    assert rating_progress(rating_cards(alice)) == (2, 2)
    assert {m.title: m.votes for m in ranked_movies(room)}["Shrek"] == 1

    rate(client, room, "Up", "skip")  # changed their mind: rating removed
    assert not Rating.objects.filter(rater__name="Alice", movie__title="Up").exists()
    rate(client, room, "Shrek", "12")  # clamped, and no longer skipped
    alice.refresh_from_db()
    assert Rating.objects.get(rater__name="Alice", movie__title="Shrek").value == 10
    assert room.movies.get(title="Shrek").pk not in alice.skipped


@pytest.mark.django_db
def test_sheet_ratings_cannot_be_overwritten(client, room, alice):
    assert rate(client, room, "Coco", "1").status_code == 409
    assert Rating.objects.get(rater__name="Alice", movie__title="Coco").value == 9
    assert not rate_gap(alice, room.movies.get(title="Coco"), "1")
    assert rate(client, room, "Up", "soon").status_code == 409


@pytest.mark.django_db
def test_only_when_asking_and_only_with_a_column(client, room, alice):
    room.settings = {"missing": "ignore"}
    room.save()
    assert "rate what you haven" not in client.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert rate(client, room, "Up", "8").status_code == 409

    room.settings = {"missing": "ask"}
    room.save()
    other = client.__class__()
    other.post(reverse("join_name", args=[room.code]), {"name": "Sam"})
    assert "rate what you haven" not in other.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert rate(other, room, "Up", "8").status_code == 409


@pytest.mark.django_db
def test_host_sees_progress_and_phones_hear_about_changes(client, room, alice, monkeypatch):
    sent = []
    monkeypatch.setattr("rooms.views.notify", lambda r, event: sent.append(event))
    rate(client, room, "Up", "7")
    assert sent == ["ratings"]

    host = client.__class__()
    host.force_login(room.host)
    html = host.get(reverse("host_room", args=[room.code])).content.decode()
    assert ">1/2</span>" in html
    host.post(reverse("save_settings", args=[room.code]), {"missing": "predict"})
    assert sent == ["ratings", "settings"]
    host.post(reverse("save_settings", args=[room.code]), {"missing": "predict", "pass_percent": "60"})
    assert sent == ["ratings", "settings"]  # no change to "missing": phones left alone
