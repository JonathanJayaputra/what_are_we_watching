"""Fill image, blurb and trailer columns of a movie sheet from Wikipedia and Wikidata.

Usage:
    python tools/enrich_sheet.py ranks.csv                 # fills blanks in place (backs up to ranks.backup.csv first)
    python tools/enrich_sheet.py ranks.csv -o out.csv      # write elsewhere
    python tools/enrich_sheet.py ranks.csv --report r.tsv  # also list which page each movie matched

- image:   the Wikipedia article's lead image (usually the poster), 500px thumbnail
- blurb:   the first two sentences of the article
- trailer: the film's "YouTube video ID" on Wikidata (P1651), usually the official trailer

Only blank cells are filled, so hand edits survive re-runs. Works on the old layout
(Movie column) and the new one (movie column). Standard library only.
"""
import argparse
import csv
import io
import json
import re
import shutil
import sys
import time
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path

WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "what-are-we-watching/0.1 (movie night planner; github.com/what_are_we_watching)"
COLUMNS = ["image", "blurb", "trailer"]

# Sheet titles whose article search gets wrong: looked up by exact article title.
ARTICLES = {
    "back to the future 2": "Back to the Future Part II",
    "back to the future 3": "Back to the Future Part III",
    "dune (david lynch)": "Dune (1984 film)",
    "sharknado 3: oh hell no!": "Sharknado 3: Oh Hell No!",
    "ballerina": "Ballerina (2025 film)",
    "spy kids 4: all the time in the world": "Spy Kids: All the Time in the World",
    "waterworld": "Waterworld",
    "transformers (just a random one of them)": "Transformers (film)",
    "the transformers: the movie": "The Transformers: The Movie",
    "transformers": "Transformers (film)",
    "transformers: revenge of the fallen": "Transformers: Revenge of the Fallen",
    "transformers: dark of the moon": "Transformers: Dark of the Moon",
    "transformers: age of extinction": "Transformers: Age of Extinction",
    "transformers: the last knight": "Transformers: The Last Knight",
    "bumblebee": "Bumblebee (film)",
    "transformers: rise of the beasts": "Transformers: Rise of the Beasts",
    "transformers one": "Transformers One",
    "jumanji: the next level (2019)": "Jumanji: The Next Level",
    "kung fu panda 3": "Kung Fu Panda 3",
    "7up": "Up (film series)",
}

# Titles in the sheet that need a nudge to find the right article.
SEARCH_HINTS = {
    "c.h.u.d. (cannibalistic humanoid underground dwellers)": "C.H.U.D. 1984 film",
    "kung fu panda 1": "Kung Fu Panda 2008 film",
    "cats": "Cats 2019 film",
    "war of the worlds": "War of the Worlds 2005 film",
    "speed": "Speed 1994 film",
    "footloose": "Footloose 1984 film",
    "labyrinth": "Labyrinth 1986 film",
    "wizards": "Wizards 1977 animated film",
    "the postman": "The Postman 1997 film",
    "mean girls": "Mean Girls 2004 film",
    "gooby": "Gooby 2009 film",
    "logan": "Logan 2017 film",
    "the room": "The Room 2003 film Wiseau",
    "evil bong": "Evil Bong 2006 film",
    "the meg": "The Meg 2018 film",
    "air bud": "Air Bud 1997 film",
    "coco": "Coco 2017 film Pixar",
    "slumberland": "Slumberland 2022 film",
    "cruella": "Cruella 2021 film",
    "christmas evil": "Christmas Evil 1980 film",
    "twisted pair": "Twisted Pair 2018 Neil Breen film",
    "how to train your dragon": "How to Train Your Dragon 2010 film",
    "puss in boots": "Puss in Boots 2011 film",
    "the lego movie": "The Lego Movie 2014",
    "sharknado": "Sharknado 2013 film",
    "batman (1966)": "Batman 1966 film",
}


def get_json(url, params, retries=5):
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if attempt == retries - 1 or exc.code not in (429, 500, 502, 503, 504):
                raise
            wait = exc.headers.get("Retry-After", "")
            time.sleep(int(wait) if wait.isdigit() else 15 * (attempt + 1))
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(5 * (attempt + 1))


def clean_title(title):
    """Strip URLs, stray spaces and non-year parentheticals; return (title, year or None)."""
    t = re.sub(r"\(?https?://\S+\)?", "", title).strip()
    year = re.search(r"\((\d{4})\)", t)
    t = re.sub(r"\s*\([^)]*\)", "", t).strip()
    return t, (year[1] if year else None)


def _norm(s):
    s = re.sub(r"\s*\([^)]*\)$", "", s)  # "Coco (2017 film)" -> "Coco"
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))


PAGE_PROPS = {
    "prop": "description|pageimages|extracts|pageprops",
    "piprop": "thumbnail", "pithumbsize": 500, "pilicense": "any",  # posters are non-free
    "exintro": 1, "explaintext": 1, "exsentences": 2, "exlimit": 8,
    "ppprop": "wikibase_item", "redirects": 1,
}


def find_article(title):
    """Best-matching film article for a sheet title, or None."""
    key = re.sub(r"\(?https?://\S+\)?", "", title).strip().lower()
    if key in ARTICLES:
        data = get_json(WIKI_API, {"action": "query", "titles": ARTICLES[key], **PAGE_PROPS})
        pages = [p for p in data.get("query", {}).get("pages", []) if not p.get("missing")]
        return pages[0] if pages else None
    hint = SEARCH_HINTS.get(key)
    name, year = clean_title(title)
    if hint and not year:
        year = (re.search(r"\b(19|20)\d{2}\b", hint) or [None])[0]
    query = hint or f"{name} {year or ''} film".replace("  ", " ")
    data = get_json(WIKI_API, {
        "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 8, **PAGE_PROPS,
    })
    pages = data.get("query", {}).get("pages", [])
    if not pages:
        return None

    def score(p):
        desc = (p.get("description") or "").lower()
        s = -0.4 * p.get("index", 0)
        if "film" in desc or "movie" in desc:
            s += 4
        if any(w in desc for w in ("television", "tv series", "novel", "video game", "soundtrack", "song", "album", "franchise")):
            s -= 3
        if _norm(p["title"]) == _norm(name):
            s += 3
        if year and year in (desc + p["title"]):
            s += 2
        if hint and _norm(p["title"]) in _norm(hint):
            s += 1
        return s

    def title_matches(p):
        a, b = _norm(p["title"]), _norm(name)
        return a == b or (len(b) >= 5 and (b in a or a in b))

    candidates = [p for p in pages if title_matches(p)]
    if not candidates:
        return None  # better blank than the wrong movie
    best = max(candidates, key=score)
    return best if score(best) > 0 else None


def trailer_plays(url):
    """False if YouTube says the video is gone, private or can't be embedded (oEmbed 401/403/404).

    Network trouble counts as playable: better to keep a link than drop it by mistake.
    """
    try:
        req = urllib.request.Request(
            "https://www.youtube.com/oembed?" + urllib.parse.urlencode({"url": url, "format": "json"}),
            headers={"User-Agent": USER_AGENT})
        urllib.request.urlopen(req, timeout=15).close()
        return True
    except urllib.error.HTTPError as exc:
        return exc.code not in (400, 401, 403, 404)
    except OSError:
        return True
    finally:
        time.sleep(0.2)


def trailers_for(qids):
    """{QID: YouTube URL} from Wikidata P1651 (the first listed video that still plays)."""
    out = {}
    qids = [q for q in qids if q]
    for i in range(0, len(qids), 50):
        data = get_json(WIKIDATA_API, {
            "action": "wbgetentities", "ids": "|".join(qids[i:i + 50]), "props": "claims",
        })
        for qid, entity in data.get("entities", {}).items():
            claims = entity.get("claims", {}).get("P1651", [])
            claims = sorted(claims, key=lambda c: c.get("rank") != "preferred")
            for c in claims:
                value = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                if c.get("rank") != "deprecated" and value:
                    url = f"https://www.youtube.com/watch?v={value}"
                    if trailer_plays(url):
                        out[qid] = url
                        break
        time.sleep(0.2)
    return out


def blurb_from(extract):
    text = re.sub(r"\s+", " ", extract or "").strip()
    return text[:500].rsplit(" ", 1)[0] + "…" if len(text) > 500 else text


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sheet")
    p.add_argument("-o", "--output", help="write here instead of filling the sheet in place")
    p.add_argument("--report", help="write a TSV of title -> matched article")
    p.add_argument("--recheck-trailers", action="store_true",
                   help="first clear trailers that no longer play (deleted, private, not embeddable)")
    args = p.parse_args(argv)

    src = Path(args.sheet)
    raw = src.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8-sig")
    delimiter = "\t" if "\t" in text.split("\n", 1)[0] else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    header = rows[0]
    lower = [h.strip().lower() for h in header]
    title_i = lower.index("movie")
    for col in COLUMNS:
        if col not in lower:
            header.append(col)
            lower.append(col)
    idx = {col: lower.index(col) for col in COLUMNS}
    width = len(header)
    rows = [header] + [r + [""] * (width - len(r)) for r in rows[1:]]

    if args.recheck_trailers:
        filled = [r for r in rows[1:] if r[idx["trailer"]].strip()]
        print(f"Checking {len(filled)} trailers…", file=sys.stderr)
        for r in filled:
            if not trailer_plays(r[idx["trailer"]].strip()):
                print(f"  cleared dead trailer: {r[title_i].strip()}", file=sys.stderr)
                r[idx["trailer"]] = ""

    todo = [r for r in rows[1:] if r[title_i].strip() and not all(r[idx[c]].strip() for c in COLUMNS)]
    print(f"Looking up {len(todo)} movies…", file=sys.stderr)
    matches = {}
    for n, r in enumerate(todo, 1):
        title = r[title_i].strip()
        try:
            matches[title] = find_article(title)
        except Exception as exc:
            print(f"  {title}: lookup failed ({exc})", file=sys.stderr)
            matches[title] = None
        if n % 20 == 0:
            print(f"  {n}/{len(todo)}", file=sys.stderr)
        time.sleep(1.0)  # stay well under Wikipedia's anonymous rate limit

    qids = [(m.get("pageprops") or {}).get("wikibase_item") for m in matches.values() if m]
    trailers = trailers_for(qids)

    report = [["sheet title", "wikipedia article", "description", "image", "blurb", "trailer"]]
    for r in todo:
        title = r[title_i].strip()
        m = matches.get(title)
        if not m:
            url_in_title = re.search(r"https?://[^\s)]+", title)
            if url_in_title and not r[idx["trailer"]].strip():
                r[idx["trailer"]] = url_in_title[0]
            report.append([title, "NOT FOUND", "", "", "", "yes" if r[idx["trailer"]] else ""])
            continue
        url_in_title = re.search(r"https?://[^\s)]+", title)
        found = {
            "image": (m.get("thumbnail") or {}).get("source", ""),
            "blurb": blurb_from(m.get("extract")),
            "trailer": trailers.get((m.get("pageprops") or {}).get("wikibase_item"), "")
            or (url_in_title[0] if url_in_title else ""),
        }
        for col in COLUMNS:
            if not r[idx[col]].strip():
                r[idx[col]] = found[col]
        report.append([title, m["title"], m.get("description", ""),
                       *("yes" if r[idx[c]] else "" for c in COLUMNS)])

    dest = Path(args.output) if args.output else src
    if not args.output:
        # Never overwrite an earlier backup: it may be the only copy of the original.
        backup, n = src.with_name(src.stem + ".backup" + src.suffix), 1
        while backup.exists():
            n += 1
            backup = src.with_name(f"{src.stem}.backup{n}{src.suffix}")
        shutil.copyfile(src, backup)
        print(f"Backed up {src.name} to {backup.name}")
    with dest.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter=delimiter, lineterminator=newline).writerows(rows)
    if args.report:
        with open(args.report, "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter="\t").writerows(report)

    filled = {c: sum(1 for r in rows[1:] if r[title_i].strip() and r[idx[c]].strip()) for c in COLUMNS}
    total = sum(1 for r in rows[1:] if r[title_i].strip())
    print(f"Wrote {dest}: " + ", ".join(f"{c} {filled[c]}/{total}" for c in COLUMNS), file=sys.stderr)


if __name__ == "__main__":
    main()
