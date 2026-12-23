import pytest
from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from config.asgi import application
from rooms.consumers import NOT_ALLOWED, member_key
from rooms.models import Member, Room
from rooms.services import ranked_movies

SHEET = b"movie,runtime,Alice,Bob\nCoco,105,9,2\nUp,96,4,10\n"


@pytest.fixture
def room(django_user_model):
    host = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    room = Room.objects.create(code="ABCD", host=host)
    from rooms.importer import parse
    from rooms.services import load_movies
    load_movies(room, parse(SHEET), "m.csv")
    return room


def join(client, room, name="", rater=""):
    return client.post(reverse("join_name", args=[room.code]), {"name": name, "rater": rater})


# --- joining ----------------------------------------------------------------

@pytest.mark.django_db
def test_join_with_name_lands_in_room(client, room):
    response = join(client, room, "  Sam   P ")
    assert response.url == reverse("joiner_room", args=[room.code])
    member = Member.objects.get()
    assert member.name == "Sam P" and member.rater is None
    assert client.session[member_key(room.id)] == member.pk
    html = client.get(response.url).content.decode()
    assert "Sam P" in html and "Coco" in html
    assert "9.00" not in html  # joiners don't see scores
    # coming back skips the name step
    assert client.get(reverse("join_name", args=[room.code])).url == response.url


@pytest.mark.django_db
def test_claiming_a_column(client, room):
    alice = room.raters.get(name="Alice")
    html = client.get(reverse("join_name", args=[room.code])).content.decode()
    assert ">Alice</option>" in html and ">Bob</option>" in html
    join(client, room, rater=str(alice.pk))  # blank name: takes the column's name
    assert Member.objects.get().name == "Alice" and Member.objects.get().rater == alice

    other = client.__class__()
    html = other.get(reverse("join_name", args=[room.code])).content.decode()
    assert ">Alice</option>" not in html  # already claimed
    html = join(other, room, "Al", str(alice.pk)).content.decode()
    assert "already claimed" in html


@pytest.mark.django_db
def test_names_are_unique_per_room_ignoring_case(client, room):
    join(client, room, "Sam")
    html = join(client.__class__(), room, "sam").content.decode()
    assert "already called sam" in html
    assert "Type a name" in join(client.__class__(), room, "   ").content.decode()


@pytest.mark.django_db
def test_joiner_page_needs_a_name_first(client, room):
    assert client.get(reverse("joiner_room", args=[room.code])).url == reverse("join_name", args=[room.code])


@pytest.mark.django_db
def test_leave_frees_name_and_column(client, room):
    join(client, room, rater=str(room.raters.get(name="Bob").pk))
    client.post(reverse("leave_room", args=[room.code]))
    assert not Member.objects.exists() and member_key(room.id) not in client.session


@pytest.mark.django_db
def test_host_sees_people_and_can_remove(client, room):
    join(client.__class__(), room, "Sam")
    client.force_login(room.host)
    html = client.get(reverse("host_room", args=[room.code])).content.decode()
    assert "Sam" in html and "/join/ABCD/" in html
    member = Member.objects.get()
    client.post(reverse("remove_member", args=[room.code, member.pk]))
    assert not Member.objects.exists()


@pytest.mark.django_db
def test_only_people_in_the_room_count(room):
    room.settings = {"count_whom": "present"}
    room.save()
    scores = {m.title: m.score for m in ranked_movies(room)}
    assert scores == {"Coco": 5.5, "Up": 7.0}  # nobody here: everyone counts
    from rooms.models import SERVER_BOOT
    Member.objects.create(room=room, name="Alice", rater=room.raters.get(name="Alice"),
                          connections=1, server_boot=SERVER_BOOT)
    Member.objects.create(room=room, name="Bob", rater=room.raters.get(name="Bob"),
                          connections=3, server_boot="before-a-restart")  # stale: not here
    scores = {m.title: m.score for m in ranked_movies(room)}
    assert scores == {"Coco": 9.0, "Up": 4.0}


# --- live connection --------------------------------------------------------

def socket(code, session_key=None):
    headers = [(b"origin", b"http://localhost")]
    if session_key:
        headers.append((b"cookie", f"sessionid={session_key}".encode()))
    return WebsocketCommunicator(application, f"/ws/room/{code}/", headers=headers)


@pytest.mark.django_db(transaction=True)
def test_socket_counts_presence_and_relays_events(client, room):
    join(client, room, "Sam")
    member = Member.objects.get()

    async def run():
        from channels.db import database_sync_to_async
        sam = socket("abcd", client.session.session_key)
        connected, _ = await sam.connect()
        assert connected
        assert await sam.receive_json_from() == {"event": "people"}  # own arrival
        assert (await database_sync_to_async(Member.objects.get)(pk=member.pk)).connections == 1

        from rooms.services import notify
        await database_sync_to_async(notify)(room, "movies")
        assert await sam.receive_json_from() == {"event": "movies"}

        await sam.disconnect()
        assert (await database_sync_to_async(Member.objects.get)(pk=member.pk)).connections == 0

    async_to_sync(run)()


@pytest.mark.django_db(transaction=True)
def test_socket_refuses_strangers_and_kicks_removed_members(client, room):
    join(client, room, "Sam")

    async def run():
        from channels.db import database_sync_to_async
        stranger = socket("ABCD")
        await stranger.connect()
        assert (await stranger.receive_output())["code"] == NOT_ALLOWED

        nowhere = socket("ZZZZ", client.session.session_key)
        await nowhere.connect()
        assert (await nowhere.receive_output())["code"] == NOT_ALLOWED

        sam = socket("ABCD", client.session.session_key)
        await sam.connect()
        await sam.receive_json_from()
        await database_sync_to_async(Member.objects.all().delete)()
        from rooms.services import notify
        await database_sync_to_async(notify)(room, "people")
        assert await sam.receive_json_from() == {"event": "people"}
        assert (await sam.receive_output())["code"] == NOT_ALLOWED

    async_to_sync(run)()


@pytest.mark.django_db
def test_upload_tells_joiners_to_refresh(client, room, monkeypatch):
    sent = []
    monkeypatch.setattr("rooms.views.notify", lambda r, event: sent.append(event))
    client.force_login(room.host)
    upload = SimpleUploadedFile("m.csv", SHEET, content_type="text/csv")
    client.post(reverse("upload_movies", args=[room.code]), {"file": upload})
    assert sent == ["movies"]


# --- switching off ratings columns -------------------------------------------

def test_clean_excluded_raters():
    from django.http import QueryDict
    from rooms.room_settings import clean
    form = QueryDict("rater_ids=1&rater_ids=2&rater_ids=3&count_rater=2")
    assert clean(form, {"excluded_raters": [2, 9]})["excluded_raters"] == [1, 3, 9]
    assert "excluded_raters" not in clean(QueryDict("rater_ids=1&count_rater=1"), {"excluded_raters": [1]})
    assert clean({}, {"excluded_raters": [4]}, checkboxes_present=False)["excluded_raters"] == [4]


@pytest.mark.django_db
def test_switched_off_column_leaves_rankings(client, room):
    client.force_login(room.host)
    alice, bob = room.raters.get(name="Alice"), room.raters.get(name="Bob")
    html = client.get(reverse("host_room", args=[room.code])).content.decode()
    assert f'name="count_rater" value="{alice.pk}" checked' in html

    html = client.post(reverse("save_settings", args=[room.code]),
                       {"rater_ids": [alice.pk, bob.pk], "count_rater": [bob.pk]}).content.decode()
    room.refresh_from_db()
    assert {m.title: m.score for m in ranked_movies(room)} == {"Coco": 2.0, "Up": 10.0}  # Bob only
    assert html.index("Up<") < html.index("Coco<")

    # a new upload brings every column back
    upload = SimpleUploadedFile("m.csv", SHEET, content_type="text/csv")
    html = client.post(reverse("upload_movies", args=[room.code]), {"file": upload}).content.decode()
    room.refresh_from_db()
    assert "excluded_raters" not in room.settings
    assert 'id="rater-columns" x-data="section(\'columns\')" hx-swap-oob="true"' in html
