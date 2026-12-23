"""Convert the old movie-night sheet to the upload layout.

Usage:
    python tools/format_sheet.py ranks.csv movies.csv

Old layout: Movie, Runtime, Column 1, <person columns>, Name, Column 2, Total, Rank, ID
New layout: movie, runtime, franchise, franchise_order, franchise_limit, <person columns>,
            image, blurb, trailer

Bookkeeping columns are dropped. Franchise and franchise_order are guessed from
titles (Shrek, Shrek 2, Shrek the Third...) and should be checked by hand.
franchise_limit is the most films to draw from that franchise (put it on any one of
its rows; blank = no limit). It starts blank unless the old sheet has the column.

If the destination already exists, its franchise, franchise_order and franchise_limit
are kept for every title it already has (so hand fixes survive a rebuild); only new
titles get guesses. Pass --fresh to guess everything again.
Image, blurb and trailer are copied if present (fill them with enrich_sheet.py),
otherwise left blank. Uses only the standard library.
"""
import argparse
import csv
import io
import re
import sys
from collections import defaultdict
from pathlib import Path

DROP = {"column 1", "column 2", "name", "total", "rank", "id"}
CARRY = ("image", "blurb", "trailer")  # kept if the old sheet has them (see enrich_sheet.py)
LIMIT = "franchise_limit"  # also kept if the old sheet has it
STOPWORDS = {"the", "a", "an", "of", "and", "in", "to", "on", "at", "for", "with"}
ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
    "eighth": 8, "ninth": 9, "tenth": 10,
}
# No bare "v" or "x": "Malcolm X" is not part 10.
ROMAN = {"ii": 2, "iii": 3, "iv": 4, "vi": 6, "vii": 7, "viii": 8, "ix": 9}
_NUMBER = r"(\d+|" + "|".join(ROMAN) + r")"


def split_title(title):
    """'Shrek the Third' -> ('Shrek', 3); 'Jumanji: The Next Level (2019)' -> ('Jumanji', None)."""
    t = re.sub(r"\s*\(\d{4}\)\s*$", "", title.strip())  # trailing (year)
    t = re.split(r"\s*(?::|\s[–—-]\s)\s*", t, maxsplit=1)[0]  # subtitle after ':' or ' - '
    m = re.match(rf"^(.*?)\s+(?:part\s+|chapter\s+|vol(?:ume)?\.?\s+)?{_NUMBER}$", t, re.I)
    if m and m[1]:
        n = m[2].lower()
        return m[1].strip(), int(n) if n.isdigit() else ROMAN[n]
    m = re.match(rf"^(.*?)\s+the\s+({'|'.join(ORDINALS)})$", t, re.I)
    if m and m[1]:
        return m[1].strip(), ORDINALS[m[2].lower()]
    return t, None


def _content_words(words):
    return [w for w in words if w.lower() not in STOPWORDS]


def _common_prefix(a, b):
    out = []
    for x, y in zip(a, b):
        if x.lower() != y.lower():
            break
        out.append(x)
    return out


def guess_franchises(titles):
    """Returns {index: (franchise, order)} for titles that look like part of a series."""
    parts = [split_title(t) for t in titles]
    groups = defaultdict(list)  # franchise key -> indexes
    names = {}
    for i, (base, _) in enumerate(parts):
        key = re.sub(r"^the\s+", "", base.lower())  # "The Transformers" joins "Transformers"
        groups[key].append(i)
        if key not in names or names[key].lower().startswith("the "):
            names[key] = base  # prefer "Transformers" over "The Transformers"

    # Merge bases that share a leading run of 2+ content words
    # ("Harry Potter and the Philosopher's Stone" + "Harry Potter and the Deathly Hallows").
    keys = list(groups)
    for a_i, a in enumerate(keys):
        for b in keys[a_i + 1:]:
            if a not in groups or b not in groups:
                continue
            prefix = _common_prefix(names[a].split(), names[b].split())
            while prefix and prefix[-1].lower() in STOPWORDS:
                prefix.pop()
            if len(_content_words(prefix)) >= 2:
                name = " ".join(prefix)
                merged = groups.pop(a) + groups.pop(b)
                key = name.lower()
                groups[key] = groups.get(key, []) + merged
                names[key] = name

    out = {}
    for key, idxs in groups.items():
        if len(idxs) < 2:
            continue  # one title on its own isn't a series
        name = names[key]
        # Explicit numbers win; the bare title counts as 1; the rest keep sheet order.
        def sort_key(i):
            base, n = parts[i]
            if n is None and re.sub(r"^the\s+", "", base.lower()) == key and titles[i].strip().lower() == base.lower():
                n = 1
            if n is None:  # "Sharknado: The 4th Awakens"
                m = re.search(r"\b(\d+)(?:st|nd|rd|th)\b", titles[i], re.I)
                n = int(m[1]) if m else None
            return (n if n is not None else float("inf"), i)
        for order, i in enumerate(sorted(idxs, key=sort_key), start=1):
            out[i] = (name, order)
    return out


def convert(rows):
    """Old rows (header first) -> (new rows, warnings)."""
    header = [h.strip() for h in rows[0]]
    lower = [h.lower() for h in header]
    try:
        movie_i, runtime_i = lower.index("movie"), lower.index("runtime")
    except ValueError:
        raise SystemExit("Expected 'Movie' and 'Runtime' columns.")
    carry = {c: lower.index(c) for c in CARRY if c in lower}
    limit_i = lower.index(LIMIT) if LIMIT in lower else None
    people = [i for i, h in enumerate(lower)
              if h and i not in (movie_i, runtime_i, limit_i) and h not in DROP and h not in CARRY]

    body = [r + [""] * (len(header) - len(r)) for r in rows[1:]]
    body = [r for r in body if r[movie_i].strip()]
    titles = [r[movie_i].strip() for r in body]
    series = guess_franchises(titles)

    out = [["movie", "runtime", "franchise", "franchise_order", LIMIT, *[header[i] for i in people],
            "image", "blurb", "trailer"]]
    warnings = []
    for n, (title, r) in enumerate(zip(titles, body)):
        franchise, order = series.get(n, ("", ""))
        runtime = r[runtime_i].strip()
        ratings = [r[i].strip() for i in people]
        if not runtime:
            warnings.append(f"{title}: no runtime")
        if not any(ratings):
            warnings.append(f"{title}: no ratings")
        extras = [r[carry[c]].strip() if c in carry else "" for c in CARRY]
        limit = r[limit_i].strip() if limit_i is not None else ""
        out.append([title, runtime, franchise, order, limit, *ratings, *extras])
    return out, warnings


FRANCHISE_COLUMNS = ("franchise", "franchise_order", LIMIT)


def keep_franchises(out, existing_rows):
    """Overwrite guessed franchise columns with the ones from an earlier output, by title.

    Returns how many titles were kept."""
    if not existing_rows:
        return 0
    header = [h.strip().lower() for h in existing_rows[0]]
    if "movie" not in header or not all(c in header for c in FRANCHISE_COLUMNS):
        return 0
    cols = [header.index(c) for c in FRANCHISE_COLUMNS]
    known = {}
    for r in existing_rows[1:]:
        r = r + [""] * (len(header) - len(r))
        known[r[header.index("movie")].strip()] = [r[i].strip() for i in cols]
    kept = 0
    for row in out[1:]:
        if row[0] in known:
            row[2:5] = known[row[0]]
            kept += 1
    return kept


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", help="old sheet: CSV export, or rows pasted into a text file (tabs)")
    p.add_argument("dest", help="where to write the new CSV")
    p.add_argument("--fresh", action="store_true", help="ignore franchise columns already in dest")
    args = p.parse_args(argv)

    with open(args.source, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    delimiter = "\t" if "\t" in text.split("\n", 1)[0] else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]

    out, warnings = convert(rows)
    kept = 0
    dest = Path(args.dest)
    if dest.exists() and not args.fresh:
        with dest.open(encoding="utf-8-sig", newline="") as f:
            kept = keep_franchises(out, list(csv.reader(f)))
    with dest.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(out)

    n_series = len({r[2] for r in out[1:] if r[2]})
    note = f"kept franchise columns for {kept} titles already in it" if kept else "franchises guessed; check them"
    print(f"Wrote {len(out) - 1} movies to {args.dest} ({n_series} franchises; {note}).")
    for w in warnings:
        print("  warning:", w, file=sys.stderr)


if __name__ == "__main__":
    main()
