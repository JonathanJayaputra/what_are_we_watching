from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.urls import reverse

from rooms.draw import eligible
from rooms.importer import parse
from rooms.models import Room
from rooms.room_settings import clean
from rooms.services import franchise_limits, franchises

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

def test_clean_limits():
    form = QueryDict("limit::Shrek=2&limit::Transformers=&limit::Cars=0&limit::Up=abc&limit::=3")
    out = clean(form, {"franchise_limits": {"Up": 4}})
    assert out["franchise_limits"] == {"Shrek": 2, "Transformers": None, "Cars": 1, "Up": 4}
    assert "franchise_limits" not in clean({}, checkboxes_present=False)


# --- draw rules -------------------------------------------------------------

def test_limit_blocks_franchise_once_reached():
    t1, t2, coco = film("T1", "Transformers", 1), film("T2", "Transformers", 2), film("Coco")
    limits = {"Transformers": 1}
    assert titles(eligible([t1, t2, coco], [], limits)) == ["T1", "T2", "Coco"]  # any one, any order
    assert titles(eligible([t2, coco], [t1], limits)) == ["Coco"]


def test_series_in_order_for_unlimited_franchises():
    s1, s2, s3 = film("S1", "Shrek", 1), film("S2", "Shrek", 2), film("S3", "Shrek", 3)
    assert titles(eligible([s2, s1, s3], [])) == ["S1"]
    assert titles(eligible([s2, s3], [s1])) == ["S2"]
    assert titles(eligible([s2, s1, s3], [], series_in_order=False)) == ["S2", "S1", "S3"]


def test_limit_two_counts_picks():
    s = [film(f"S{i}", "Shrek", i) for i in (1, 2, 3)]
    assert titles(eligible(s[1:], s[:1], {"Shrek": 2})) == ["S2", "S3"]
    assert titles(eligible(s[2:], s[:2], {"Shrek": 2})) == []


# --- room -------------------------------------------------------------------

@pytest.fixture
def room(client, django_user_model):
    user = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    client.force_login(user)
    room = Room.objects.create(code="ABCD", host=user)
    upload = SimpleUploadedFile("m.csv", SHEET.encode(), content_type="text/csv")
    html = client.post(reverse("upload_movies", args=[room.code]), {"file": upload}).content.decode()
    assert 'id="franchise-limits" class="space-y-2" hx-swap-oob="true"' in html
    return room


@pytest.mark.django_db
def test_sheet_limits_then_host_override(client, room):
    assert [(f["name"], f["count"], f["limit"]) for f in franchises(room)] == [
        ("Transformers", 2, 1), ("Shrek", 2, None)]
    html = client.get(reverse("host_room", args=[room.code])).content.decode()
    assert 'name="limit::Transformers" value="1"' in html

    client.post(reverse("save_settings", args=[room.code]), {"limit::Transformers": "", "limit::Shrek": "1"})
    room.refresh_from_db()
    assert franchise_limits(room) == {"Shrek": 1}  # host cleared Transformers' sheet limit


@pytest.mark.django_db
def test_reupload_resets_host_limits(client, room):
    client.post(reverse("save_settings", args=[room.code]), {"limit::Transformers": "2"})
    upload = SimpleUploadedFile("m.csv", SHEET.encode(), content_type="text/csv")
    client.post(reverse("upload_movies", args=[room.code]), {"file": upload})
    room.refresh_from_db()
    assert franchise_limits(room) == {"Transformers": 1}
