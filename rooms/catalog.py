"""Quick add: movies to put on a room's list without uploading a sheet.

Two sources: the host's own movies (from their other lists, and ones taken off this list),
and a Wikipedia search, which comes with a poster, a blurb, and the runtime and trailer from
Wikidata. Searches are cached for a day; Wikipedia being slow or down never breaks the page.
"""
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

from .models import Movie

WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "what-are-we-watching/0.1 (movie night planner)"
TIMEOUT = 6
NOT_FILMS = ("television", "tv series", "novel", "video game", "soundtrack", "song", "album",
             "franchise", "film series", "character", "musical", "play by", "score", "festival", "award",
             "studio", "company", "director", "actor", "actress", "filmmaker", "film critic")
MINUTES = {"Q7727": 1, "Q11574": 1 / 60, "Q25235": 60}  # Wikidata units: minute, second, hour


class Unavailable(Exception):
    """Wikipedia didn't answer in time."""


def norm(title):
    """Titles compared loosely: "The LEGO Movie" == "the lego movie"."""
    return re.sub(r"[^a-z0-9]", "", title.lower().replace("&", "and"))


def _get(url, params):
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.load(resp)
    except (OSError, ValueError) as exc:
        raise Unavailable from exc
    if "error" in data:  # rate limited, maxlag...: an answer, but not a real one
        raise Unavailable(data["error"].get("code", ""))
    return data


def is_film(description):
    d = (description or "").lower()
    return ("film" in d or "movie" in d) and not any(w in d for w in NOT_FILMS)


def blurb_from(extract):
    text = re.sub(r"\s+", " ", extract or "").strip()
    return text[:500].rsplit(" ", 1)[0] + "…" if len(text) > 500 else text


def _facts(qids):
    """{QID: {"runtime": minutes or None, "trailer": YouTube URL or ""}} from Wikidata."""
    data = _get(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(qids), "props": "claims"})
    out = {}
    for qid, entity in data.get("entities", {}).items():
        claims = entity.get("claims", {})
        runtime = None
        for c in claims.get("P2047", []):  # duration
            value = c.get("mainsnak", {}).get("datavalue", {}).get("value", {})
            unit = str(value.get("unit", "")).rsplit("/", 1)[-1]
            if unit in MINUTES and c.get("rank") != "deprecated":
                runtime = round(float(value["amount"]) * MINUTES[unit]) or None
                break
        trailer = ""
        for c in sorted(claims.get("P1651", []), key=lambda c: c.get("rank") != "preferred"):  # YouTube ID
            value = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if value and c.get("rank") != "deprecated":
                trailer = f"https://www.youtube.com/watch?v={value}"
                break
        out[qid] = {"runtime": runtime, "trailer": trailer}
    return out


def search_wikipedia(query, limit=12):
    """Films on Wikipedia matching the query, best first. Raises Unavailable."""
    query = " ".join(query.split())[:100]
    key = "waww:wiki:" + hashlib.sha1(query.lower().encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached
    data = _get(WIKI_API, {
        "action": "query", "generator": "search", "gsrsearch": f"{query} film", "gsrlimit": 20,
        "prop": "description|pageimages|extracts|pageprops",
        "piprop": "thumbnail", "pithumbsize": 500, "pilicense": "any",  # posters are non-free
        "exintro": 1, "explaintext": 1, "exsentences": 2, "exlimit": 20, "ppprop": "wikibase_item",
    })
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    films = [p for p in pages if is_film(p.get("description"))][:limit]
    qids = [p.get("pageprops", {}).get("wikibase_item") for p in films]
    try:
        facts = _facts([q for q in qids if q]) if any(qids) else {}
        complete = True
    except Unavailable:  # still worth showing: the host types the runtime in
        facts, complete = {}, False
    results = []
    for page, qid in zip(films, qids):
        year = re.search(r"\b(18|19|20)\d{2}\b", f'{page["title"]} {page.get("description", "")}')
        results.append({
            "title": re.sub(r"\s*\([^)]*\bfilm\)$", "", page["title"]),
            "year": year[0] if year else "",
            "image": page.get("thumbnail", {}).get("source", ""),
            "blurb": blurb_from(page.get("extract")),
            **facts.get(qid, {"runtime": None, "trailer": ""}),
        })
    if results and complete:  # anything less may be a hiccup: ask again next time
        cache.set(key, results, 60 * 60 * 24)
    return results


def library(room, query=""):
    """The host's movies that aren't on this list: ones taken off it first, then their other
    lists (newest first). One per title."""
    on_list = {norm(t) for t in room.movies.values_list("title", flat=True)}
    q = norm(query)
    mine = Movie.all_objects.filter(room__host_id=room.host_id).select_related("room")
    mine = sorted(mine, key=lambda m: (m.room_id != room.id, -m.room.created_at.timestamp(), m.position))
    seen, out = set(), []
    for m in mine:
        k = norm(m.title)
        if k in on_list or k in seen or (q and q not in k):
            continue
        seen.add(k)
        out.append(m)
    return out
