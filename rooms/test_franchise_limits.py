from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.urls import reverse

from rooms.draw import eligible
from rooms.importer import parse
from rooms.models import Room
from rooms.room_settings import clean
from rooms.services import franchise_limits, franchise_starts, franchises

SHEET = (
    "movie,runtime,franchise,franchise_order,franchise_limit,Alice\n"
    "Transformers,144,Transformers,1,1,9\n"
    "Bumblebee,114,Transformers,2,,7\n"
    "Shrek,90,Shrek,1,,8\n"
    "Shrek 2,93,Shrek,2,,8\n"
    "Coco,105,,,,9\n"
)


def film(title, franchise="", order=None):
    return SimpleNamespace(title=title, franchise=franchise, franchise_order=order)


def titles(movies):
    return [m.title for m in movies]


# --- import -----------------------------------------------------------------

def test_importer_reads_limit():
    movies = parse(SHEET).movies
    assert [m.franchise_limit for m in movies] == [1, None, None, None, None]
    assert parse(SHEET).raters == ["Alice"]


# --- settings ---------------------------------------------------------------

def test_clean_limits_and_starts():
    form = QueryDict("limit::Shrek=2&start::Shrek=on&limit::Transformers=&limit::Cars=0&limit::Up=abc&limit::=3")
    out = clean(form, {"franchise_limits": {"Up": 4}, "franchise_starts": {"Up": True}})
    assert out["franchise_limits"] == {"Shrek": 2, "Transformers": None, "Cars": 1, "Up": 4}
    assert out["franchise_starts"] == {"Shrek": True, "Transformers": False, "Cars": False, "Up": False}
    assert "franchise_limits" not in clean({}, checkboxes_present=False)


# --- draw rules -------------------------------------------------------------

def test_limit_blocks_franchise_once_reached():
    t1, t2, coco = film("T1", "Transformers", 1), film("T2", "Transformers", 2), film("Coco")
    limits = {"Transformers": 1}
    assert titles(eligible([t1, t2, coco], [], limits)) == ["T1", "T2", "Coco"]  # any one, any order
    assert titles(eligible([t2, coco], [t1], limits)) == ["Coco"]


def test_from_start_offers_next_in_series():
    s1, s2, s3 = film("S1", "Shrek", 1), film("S2", "Shrek", 2), film("S3", "Shrek", 3)
    extra = film("Shrek special", "Shrek")  # no order: always offered
    assert titles(eligible([s2, s1, s3, extra], [], from_start={"Shrek"})) == ["S1", "Shrek special"]
    assert titles(eligible([s2, s3], [s1], from_start={"Shrek"})) == ["S2"]
    assert titles(eligible([s2, s1, s3], [])) == ["S2", "S1", "S3"]


def test_limit_and_from_start_together():
    s = [film(f"S{i}", "Shrek", i) for i in (1, 2, 3)]
    rules = {"limits": {"Shrek": 2}, "from_start": {"Shrek"}}
    assert titles(eligible(s, [], **rules)) == ["S1"]
    assert titles(eligible(s[1:], s[:1], **rules)) == ["S2"]
    assert titles(eligible(s[2:], s[:2], **rules)) == []


# --- room -------------------------------------------------------------------

@pytest.fixture
def room(client, django_user_model):
    user = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    client.force_login(user)
    room = Room.objects.create(code="ABCD", host=user)
    upload = SimpleUploadedFile("m.csv", SHEET.encode(), content_type="text/csv")
    html = client.post(reverse("upload_movies", args=[room.code]), {"file": upload}).content.decode()
    assert 'id="franchise-limits" x-data="section(\'franchises\')" hx-swap-oob="true"' in html
    return room


@pytest.mark.django_db
def test_sheet_limits_then_host_override(client, room):
    assert [(f["name"], f["count"], f["limit"], f["from_start"]) for f in franchises(room)] == [
        ("Transformers", 2, 1, False), ("Shrek", 2, None, False)]
    html = client.get(reverse("host_room", args=[room.code])).content.decode()
    assert 'name="limit::Transformers" value="1"' in html
    assert 'checked' not in html.split('id="franchise-limits"')[1].split("</fieldset>")[0]  # from #1 starts off

    client.post(reverse("save_settings", args=[room.code]),
                {"limit::Transformers": "", "start::Transformers": "on", "limit::Shrek": "1"})
    room.refresh_from_db()
    assert franchise_limits(room) == {"Shrek": 1}  # host cleared Transformers' sheet limit
    assert franchise_starts(room) == {"Transformers"}


@pytest.mark.django_db
def test_reupload_resets_host_limits(client, room):
    client.post(reverse("save_settings", args=[room.code]), {"limit::Transformers": "2", "start::Transformers": "on"})
    upload = SimpleUploadedFile("m.csv", SHEET.encode(), content_type="text/csv")
    client.post(reverse("upload_movies", args=[room.code]), {"file": upload})
    room.refresh_from_db()
    assert franchise_limits(room) == {"Transformers": 1}
    assert franchise_starts(room) == set()


# --- movie rows -------------------------------------------------------------

@pytest.mark.parametrize("url, embed", [
    ("https://www.youtube.com/watch?v=xDbnHoyyNWA", "https://www.youtube-nocookie.com/embed/xDbnHoyyNWA"),
    ("https://youtu.be/xDbnHoyyNWA?t=3", "https://www.youtube-nocookie.com/embed/xDbnHoyyNWA"),
    ("https://www.youtube.com/watch?feature=x&v=xDbnHoyyNWA", "https://www.youtube-nocookie.com/embed/xDbnHoyyNWA"),
    ("https://www.youtube.com/playlist?list=PL123_abc", "https://www.youtube-nocookie.com/embed/videoseries?list=PL123_abc"),
    ("https://vimeo.com/123", ""),
    ("", ""),
])
def test_youtube_embed(url, embed):
    from rooms.models import youtube_embed
    assert youtube_embed(url) == embed


@pytest.mark.django_db
def test_rows_show_blurb_and_trailer(client, django_user_model):
    user = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    client.force_login(user)
    room = Room.objects.create(code="ABCD", host=user)
    sheet = "movie,runtime,blurb,trailer,Alice\nCoco,105,A boy and a guitar.,https://youtu.be/xDbnHoyyNWA,9\n"
    upload = SimpleUploadedFile("m.csv", sheet.encode(), content_type="text/csv")
    html = client.post(reverse("upload_movies", args=[room.code]), {"file": upload}).content.decode()
    assert html.count("A boy and a guitar.") == 2  # one-line preview + full text when expanded
    assert 'src="https://www.youtube-nocookie.com/embed/xDbnHoyyNWA"' in html
