import pytest
from django.urls import reverse

from rooms import catalog
from rooms.importer import parse
from rooms.models import Movie, Rating, Room
from rooms.services import load_movies, ranked_movies

WIKI = [
    {"title": "Ratatouille", "year": "2007", "runtime": 111, "image": "https://img/r.jpg",
     "blurb": "A rat cooks.", "trailer": "https://www.youtube.com/watch?v=abcdefghijk"},
    {"title": "Up", "year": "2009", "runtime": 96, "image": "", "blurb": "", "trailer": ""},
    {"title": "Obscure Short", "year": "1999", "runtime": None, "image": "", "blurb": "", "trailer": ""},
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
    assert rat.runtime_minutes == 111 and rat.image == "" and rat.trailer_embed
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
        {"title": "Heat", "year": "1995", "image": "", "blurb": "Crime.", "runtime": None, "trailer": ""}]
    catalog.search_wikipedia("heat")
    assert len(calls) == 4  # not cached while incomplete
