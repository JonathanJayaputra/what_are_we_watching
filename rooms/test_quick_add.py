import pytest
from django.urls import reverse

from rooms import catalog
from rooms.importer import parse
from rooms.models import Movie, Rating, Room
from rooms.services import load_movies, ranked_movies

WIKI = [
    {"title": "Ratatouille", "year": "2007", "runtime": 111, "image": "https://img/r.jpg",
     "blurb": "A rat cooks."},
    {"title": "Up", "year": "2009", "runtime": 96, "image": "", "blurb": ""},
    {"title": "Obscure Short", "year": "1999", "runtime": None, "image": "", "blurb": ""},
]


@pytest.fixture
def host(client, django_user_model, monkeypatch):
    user = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    room = Room.objects.create(code="ABCD", host=user)
    load_movies(room, parse("movie,runtime,Alice\nCoco,100,9\nUp,90,7\nShrek,90,6\n"), "m.csv")
    old = Room.objects.create(code="WXYZ", host=user)
    load_movies(old, parse("movie,runtime,franchise\nHeat,170,\nShrek 2,93,Shrek\n"), "old.csv")
    monkeypatch.setattr("rooms.views.notify", lambda r, e: None)
    monkeypatch.setattr(catalog, "search_wikipedia", lambda q: WIKI)
    client.force_login(user)
    return room, client


def grid(client, q=""):
    return client.get(reverse("quick_add", args=["ABCD"]), {"q": q}).content.decode()


@pytest.mark.django_db
def test_remove_and_put_back_keeps_ratings(host):
    room, client = host
    coco = room.movies.get(title="Coco")
    html = client.post(reverse("remove_movie", args=["ABCD", coco.pk])).content.decode()
    assert "Coco" not in html
    assert [m.title for m in ranked_movies(room)] == ["Up", "Shrek"]
    assert "taken off this list" in grid(client) and "Coco" in grid(client)

    client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": coco.pk})
    assert [m.title for m in ranked_movies(room)][0] == "Coco"  # its 9 is still there
    assert Rating.objects.filter(movie=coco).count() == 1


@pytest.mark.django_db
def test_add_from_another_list(host):
    room, client = host
    html = grid(client)
    assert "from your other lists" in html and "Heat" in html and ">Shrek<" not in html  # already on it
    assert "Shrek 2" in grid(client, "shrek")
    heat = Movie.objects.get(title="Heat")
    html = client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": heat.pk}).content.decode()
    assert "added" in html
    assert room.movies.filter(title="Heat").count() == 1 and Movie.objects.filter(title="Heat").count() == 2
    shrek2 = Movie.objects.get(title="Shrek 2")
    html = client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": shrek2.pk}).content.decode()
    assert 'id="franchise-limits"' in html  # the new franchise shows up in settings


@pytest.mark.django_db
def test_add_from_wikipedia(host):
    room, client = host
    html = grid(client, "rat")
    assert "from wikipedia" in html and "Ratatouille" in html and "2007 · 111 min" in html
    assert "already on the list" in html  # Up
    assert 'name="runtime" type="number"' in html  # Obscure Short needs one

    add = reverse("quick_add_movie", args=["ABCD"])
    client.post(add, {**WIKI[0], "runtime": "111", "image": "javascript:alert(1)"})
    rat = room.movies.get(title="Ratatouille")
    assert rat.runtime_minutes == 111 and rat.image == ""
    assert client.post(add, {"title": "Obscure Short", "runtime": ""}).status_code == 422


@pytest.mark.django_db
def test_wikipedia_down(host, monkeypatch):
    def down(q):
        raise catalog.Unavailable
    monkeypatch.setattr(catalog, "search_wikipedia", down)
    assert "Couldn't reach Wikipedia" in grid(host[1], "rat")


@pytest.mark.django_db
def test_locked_once_drawing(host, django_user_model, client):
    room, owner = host
    Room.objects.filter(pk=room.pk).update(phase=Room.DRAWING)
    coco = room.movies.get(title="Coco")
    assert owner.post(reverse("remove_movie", args=["ABCD", coco.pk])).status_code == 403
    stranger = django_user_model.objects.create_user("other", password="pw-for-tests-only")
    owner.force_login(stranger)
    assert owner.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": coco.pk}).status_code == 404


def test_film_filter():
    assert catalog.is_film("2007 American animated film")
    assert not catalog.is_film("American television series")
    assert not catalog.is_film("film series")
    assert not catalog.is_film("2007 film score by Michael Giacchino")
    assert not catalog.is_film("American film director")


def test_search_survives_wikidata_being_busy(monkeypatch):
    from django.core.cache import cache
    cache.clear()
    calls = []

    def fake_get(url, params):
        calls.append(url)
        if url == catalog.WIKIDATA_API:
            raise catalog.Unavailable("429")
        return {"query": {"pages": [{"index": 1, "title": "Heat (1995 film)", "description": "film by Michael Mann",
                                      "pageprops": {"wikibase_item": "Q1"}, "extract": "Crime."}]}}
    monkeypatch.setattr(catalog, "_get", fake_get)
    assert catalog.search_wikipedia("heat") == [
        {"title": "Heat", "year": "1995", "image": "", "blurb": "Crime.", "runtime": None}]
    catalog.search_wikipedia("heat")
    assert len(calls) == 4  # not cached while incomplete


@pytest.mark.django_db
def test_lineup_add_and_remove_during_the_draw(host):
    from rooms import night
    from rooms.models import Pick
    room, client = host
    room.settings = {**room.settings, "draw_method": "best", "cycle_animation": False, "time_hours": 4}
    room.save()
    client.post(reverse("host_start", args=["ABCD"]))
    voting = night.current_pick(room)
    assert voting.movie.title == "Coco"

    html = grid(client)
    assert "in the pool" in html and "Coco" not in html.split("from your other lists")[0]  # being voted on
    up = room.movies.get(title="Up")
    assert "in the lineup" in client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": up.pk}).content.decode()
    # from Wikipedia: joins the list and the lineup
    client.post(reverse("quick_add_movie", args=["ABCD"]), {**WIKI[0], "runtime": "111"})
    assert [m.title for m in night.lineup(room)] == ["Up", "Ratatouille"]
    assert night.current_pick(room).pk == voting.pk  # the vote carries on
    assert night.current_pick(room).status == Pick.VOTING

    # too long, already in, being voted on
    heat = Movie.objects.get(title="Heat")
    r = client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": heat.pk})
    assert r.status_code == 422 and "Doesn't fit" in r.content.decode()
    assert not room.movies.filter(title="Heat").exists()  # rolled back
    assert "Already in the lineup" in client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": up.pk}).content.decode()
    coco = room.movies.get(title="Coco")
    assert "voted on" in client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": coco.pk}).content.decode()

    # taking out: an added one is gone, a drawn one is set aside
    client.post(reverse("remove_from_lineup", args=["ABCD", up.pk]))
    assert [m.title for m in night.lineup(room)] == ["Ratatouille"] and not Pick.objects.filter(movie=up).exists()
    night.override(voting, "accept")
    client.post(reverse("remove_from_lineup", args=["ABCD", coco.pk]))
    voting.refresh_from_db()
    assert voting.status == Pick.SKIPPED and [m.title for m in night.lineup(room)] == ["Ratatouille"]
    nxt = night.draw_next(room)
    assert nxt.movie.title != "Coco" and nxt.number == 4  # numbers carry on past the added ones

    rows = night.history_rows(room)
    assert [r["result"] for r in rows] == ["skipped", "added by the host", "still voting"]


@pytest.mark.django_db
def test_lineup_edit_after_the_night(host):
    from rooms import night
    room, client = host
    room.settings = {**room.settings, "draw_method": "best", "cycle_animation": False}
    room.save()
    client.post(reverse("host_start", args=["ABCD"]))
    client.post(reverse("host_end", args=["ABCD"]))
    html = client.get(reverse("host_room", args=["ABCD"])).content.decode()
    assert "+ quick add" in html and "Add to the lineup" in html
    shrek = room.movies.get(title="Shrek")
    client.post(reverse("quick_add_movie", args=["ABCD"]), {"movie_id": shrek.pk})
    assert [m.title for m in night.lineup(room)] == ["Shrek"]
    assert "Take Shrek out of the lineup" in client.get(reverse("host_room", args=["ABCD"])).content.decode()


@pytest.mark.django_db
def test_lineup_reorder(host):
    from rooms import night
    room, client = host
    room.settings = {**room.settings, "draw_method": "best", "cycle_animation": False, "time_hours": 6}
    room.save()
    client.post(reverse("host_start", args=["ABCD"]))
    for title in ("Up", "Shrek"):
        night.add_to_lineup(room, room.movies.get(title=title))
    up, shrek = room.movies.get(title="Up"), room.movies.get(title="Shrek")
    html = client.get(reverse("host_room", args=["ABCD"])).content.decode()
    assert 'x-data="lineupSort"' in html and "Move Up (drag, or arrow keys)" in html

    html = client.post(reverse("reorder_lineup", args=["ABCD"]), {"order": f"{shrek.pk},{up.pk}"}).content.decode()
    assert [m.title for m in night.lineup(room)] == ["Shrek", "Up"]
    assert html.index("Move Shrek") < html.index("Move Up")  # the stage comes back in the new order

    # a movie that joins later goes to the end
    night.override(night.current_pick(room), "accept")  # Coco
    assert [m.title for m in night.lineup(room)] == ["Shrek", "Up", "Coco"]

    # a stale order (the lineup changed meanwhile) or junk changes nothing
    for order in (f"{up.pk},{shrek.pk}", "x,y"):
        html = client.post(reverse("reorder_lineup", args=["ABCD"]), {"order": order}).content.decode()
        assert 'role="alert"' in html
    assert [m.title for m in night.lineup(room)] == ["Shrek", "Up", "Coco"]
