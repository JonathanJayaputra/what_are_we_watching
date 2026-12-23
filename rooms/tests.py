import pytest
from django.urls import reverse


def test_landing_has_both_buttons(client):
    html = client.get(reverse("landing")).content.decode()
    assert reverse("create_room") in html
    assert reverse("join_room") in html
    assert "create room" in html and "join room" in html


def test_create_room_requires_login(client):
    response = client.get(reverse("create_room"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


@pytest.mark.django_db
def test_create_room_page_after_login(client, django_user_model):
    django_user_model.objects.create_user("host", password="pw-for-tests-only")
    assert client.login(username="host", password="pw-for-tests-only")
    response = client.get(reverse("create_room"))
    assert response.status_code == 200
    assert "signed in as host" in response.content.decode()
    assert "new room" in response.content.decode()


@pytest.mark.django_db
def test_login_page_logs_in_and_returns_to_create(client, django_user_model):
    django_user_model.objects.create_user("host", password="pw-for-tests-only")
    response = client.post(
        reverse("login"),
        {"username": "host", "password": "pw-for-tests-only", "next": reverse("create_room")},
    )
    assert response.status_code == 302
    assert response.url == reverse("create_room")


@pytest.mark.parametrize(
    "typed, message",
    [("ab", "Room codes are 4 letters."), ("ab-cd", "No open room with code ABCD.")],
)
@pytest.mark.django_db
def test_join_room_cleans_code(client, typed, message):
    response = client.post(reverse("join_room"), {"code": typed})
    assert message in response.content.decode()


def test_no_signup_page(client):
    assert client.get("/accounts/signup/").status_code == 404


# --- rooms and uploads -------------------------------------------------------

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402

from rooms.models import BLOCKED_CODES, Movie, Room, new_code  # noqa: E402

SHEET = b"movie,runtime,Alice,Bob,trailer\nCoco,105,9,7,javascript:alert(1)\nUp,96,10,,https://youtu.be/x\nShrek,90,8,,\n"


@pytest.fixture
def host(client, django_user_model):
    user = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    client.force_login(user)
    return user


@pytest.mark.django_db
def test_new_code_is_four_letters_and_unique_among_open_rooms(host, monkeypatch):
    codes = iter("ABCD" "ABCD" "WXYZ")
    monkeypatch.setattr("rooms.models.secrets.choice", lambda letters: next(codes))
    Room.objects.create(code="ABCD", host=host)
    assert new_code() == "WXYZ"
    assert all(len(c) == 4 and c.isalpha() and c.isupper() for c in BLOCKED_CODES)


@pytest.mark.django_db
def test_closed_room_code_can_be_reused(host):
    from django.utils import timezone

    Room.objects.create(code="ABCD", host=host, closed_at=timezone.now())
    Room.objects.create(code="ABCD", host=host)  # no IntegrityError


@pytest.mark.django_db
def test_create_room_then_upload_ranks_movies(client, host):
    response = client.post(reverse("create_room"))
    room = Room.objects.get(host=host)
    assert response.url == reverse("host_room", args=[room.code])

    upload = SimpleUploadedFile("movies.csv", SHEET, content_type="text/csv")
    html = client.post(reverse("upload_movies", args=[room.code]), {"file": upload}).content.decode()
    assert "Loaded 3 movies and 2 people" in html
    # Up (10) first; Coco ((9+7)/2 = 8) and Shrek (8) tie, sheet order breaks it
    titles = [t for t in ("Up", "Coco", "Shrek")]
    positions = [html.index(f'font-title text-lg">{t}<') for t in titles]
    assert positions == sorted(positions)
    assert Movie.objects.get(title="Coco").trailer == ""  # javascript: link dropped
    assert Movie.objects.get(title="Up").trailer == "https://youtu.be/x"


@pytest.mark.django_db
def test_upload_shared_ranks(client, host):
    from rooms.services import ranked_movies

    room = Room.objects.create(code="ABCD", host=host)
    client.post(reverse("upload_movies", args=["abcd"]), {"pasted": SHEET.decode()})
    assert [(m.title, m.rank, m.score) for m in ranked_movies(room)] == [
        ("Up", 1, 10.0), ("Coco", 2, 8.0), ("Shrek", 2, 8.0)
    ]


@pytest.mark.django_db
def test_reupload_replaces_list(client, host):
    room = Room.objects.create(code="ABCD", host=host)
    url = reverse("upload_movies", args=[room.code])
    client.post(url, {"pasted": SHEET.decode()})
    client.post(url, {"pasted": "movie,runtime,Cara\nHeat,170,6\n"})
    assert list(room.movies.values_list("title", flat=True)) == ["Heat"]
    assert list(room.raters.values_list("name", flat=True)) == ["Cara"]


@pytest.mark.django_db
def test_bad_upload_shows_error_and_keeps_list(client, host):
    room = Room.objects.create(code="ABCD", host=host)
    url = reverse("upload_movies", args=[room.code])
    client.post(url, {"pasted": SHEET.decode()})
    html = client.post(url, {"pasted": "title,length\n"}).content.decode()
    assert "No movies could be read" in html
    assert room.movies.count() == 3


@pytest.mark.django_db
def test_only_the_host_sees_their_room(client, host, django_user_model):
    room = Room.objects.create(code="ABCD", host=host)
    other = django_user_model.objects.create_user("other", password="x-pw-for-tests")
    client.force_login(other)
    assert client.get(reverse("host_room", args=[room.code])).status_code == 404
    assert client.post(reverse("upload_movies", args=[room.code]), {"pasted": "x"}).status_code == 404


@pytest.mark.django_db
def test_join_finds_open_room(client, host):
    Room.objects.create(code="ABCD", host=host)
    response = client.post(reverse("join_room"), {"code": "abcd"})
    assert response.url == reverse("join_name", args=["ABCD"])


def test_template_comments_are_single_line():
    """{# #} comments can't span lines: Django prints a multi-line one as text."""
    from pathlib import Path
    from django.conf import settings
    bad = []
    for path in Path(settings.BASE_DIR, "templates").rglob("*.html"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.count("{#") > line.count("#}"):
                bad.append(f"{path.name}:{n}")
    assert not bad, f"use {{% comment %}} for these: {bad}"
