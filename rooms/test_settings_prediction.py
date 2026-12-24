import pytest
from django.http import QueryDict
from django.urls import reverse

from rooms.prediction import predict, similarity
from rooms.room_settings import DEFAULTS, clean


# --- settings ---------------------------------------------------------------

def test_clean_defaults():
    assert clean({}, checkboxes_present=False) == DEFAULTS


def test_clean_clamps_and_ignores_junk():
    out = clean({"pass_percent": "250", "vote_seconds": "-4", "time_hours": "abc",
                 "draw_method": "telepathy", "surprise": "nan", "lockin_seconds": "7.6", "evil": "1"})
    assert out["pass_percent"] == 100 and out["vote_seconds"] == 5 and out["lockin_seconds"] == 8
    assert out["time_hours"] == DEFAULTS["time_hours"] and out["draw_method"] == DEFAULTS["draw_method"]
    assert out["surprise"] == DEFAULTS["surprise"] and "evil" not in out


def test_clean_checkboxes():
    form = QueryDict("secret_ballot=on&missing=predict")
    out = clean(form, {"series_in_order": True, "time_hours": 8})
    assert out["secret_ballot"] is True
    assert out["series_in_order"] is False  # unticked boxes aren't submitted
    assert out["time_hours"] == 8 and out["missing"] == "predict"
    assert clean({}, {"veto": True}, checkboxes_present=False)["veto"] is True


# --- prediction -------------------------------------------------------------

def test_similarity_needs_overlap_and_tracks_taste():
    a = {1: 9, 2: 2, 3: 8, 4: 3}
    same = {1: 8, 2: 1, 3: 9, 4: 2}
    opposite = {1: 2, 2: 9, 3: 3, 4: 8}
    mean = lambda d: sum(d.values()) / len(d)  # noqa: E731
    assert similarity(a, same, mean(a), mean(same)) > 0.9
    assert similarity(a, opposite, mean(a), mean(opposite)) < -0.9
    assert similarity({1: 5, 2: 6}, {1: 5, 2: 6}, 5.5, 5.5) == 0.0  # only 2 shared


def test_predict_follows_similar_people():
    ratings = {
        "me": {1: 9, 2: 2, 3: 8, 4: 3},
        "twin": {1: 9, 2: 1, 3: 9, 4: 2, 5: 10},
        "contrarian": {1: 2, 2: 9, 3: 3, 4: 8, 5: 1},
    }
    p = predict(ratings, [1, 2, 3, 4, 5])
    assert set(p["me"]) == {5}
    assert p["me"][5] > 8  # my twin loved it; the contrarian's dislike is ignored
    assert p["twin"] == {} and p["contrarian"] == {}


def test_predict_falls_back_and_clamps():
    p = predict({"a": {1: 10}, "b": {2: 4}}, [1, 2, 3])
    assert p["a"][2] == 4  # nobody similar: movie average
    assert p["a"][3] == 10  # nobody rated it: own average
    noisy = predict({"a": {1: 10}, "b": {2: 4}}, [1, 2, 3], noise=50, seed=1)
    assert all(1 <= v <= 10 for d in noisy.values() for v in d.values())
    assert noisy == predict({"a": {1: 10}, "b": {2: 4}}, [1, 2, 3], noise=50, seed=1)  # seeded


# --- the settings endpoint ------------------------------------------------------

@pytest.mark.django_db
def test_settings_save_and_rerank(client, django_user_model):
    from rooms.models import Room

    host = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    client.force_login(host)
    room = Room.objects.create(code="ABCD", host=host)
    sheet = (
        "movie,runtime,A,B,C\n"
        "One,90,9,9,\n"   # C hasn't rated One
        "Two,90,8,8,8\n"
        "Three,90,2,2,2\n"
        "Four,90,7,7,7\n"
        "Five,90,1,1,1\n"
    )
    client.post(reverse("upload_movies", args=[room.code]), {"pasted": sheet})
    html = client.get(reverse("host_room", args=[room.code])).content.decode()
    assert "Missing ratings" in html and "start the show" in html

    html = client.post(reverse("save_settings", args=[room.code]),
                       {"missing": "predict", "pass_percent": "75"}).content.decode()
    room.refresh_from_db()
    assert room.settings["missing"] == "predict" and room.settings["pass_percent"] == 75
    assert "1 predicted" in html  # C's rating of One was predicted
