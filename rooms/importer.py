"""Read an uploaded movie list (CSV, TSV, pasted sheet rows or .xlsx) into plain data.

Never raises on bad cell values: runtimes it can't read skip the row, ratings are
clamped to 1-10, and non-numeric ratings become blank. Everything skipped or
ignored is reported back so the host can fix the sheet.
"""
import csv
import io
import re
from dataclasses import dataclass, field

RATING_MIN, RATING_MAX = 1.0, 10.0

# Header (lower-cased, punctuation stripped) -> field name
KNOWN_COLUMNS = {
    "movie": "title", "title": "title", "film": "title",
    "runtime": "runtime", "length": "runtime", "duration": "runtime",
    "franchise": "franchise", "series": "franchise",
    "franchise order": "franchise_order", "franchiseorder": "franchise_order", "order": "franchise_order",
    "franchise limit": "franchise_limit", "franchiselimit": "franchise_limit", "limit": "franchise_limit",
    "max from franchise": "franchise_limit", "franchise max": "franchise_limit",
    "image": "image", "poster": "image", "image url": "image",
    "blurb": "blurb", "description": "blurb", "summary": "blurb",
    "selected": "selected", "select": "selected",
}
# A "selected" cell that selects the movie (any other non-blank value, like "no" or 0, doesn't)
SELECTED_YES = {"yes", "y", "1", "true", "x", "✓", "✔", "selected"}
# Numeric columns that are bookkeeping, not a person's ratings.
NOT_RATERS = {"total", "rank", "id", "score", "average", "avg", "mean", "sum", "count"}


@dataclass
class ParsedMovie:
    title: str
    runtime_minutes: int
    franchise: str = ""
    franchise_order: int | None = None
    franchise_limit: int | None = None  # most films to draw from the franchise
    image: str = ""
    blurb: str = ""
    ratings: dict[str, float] = field(default_factory=dict)  # rater name -> 1..10
    selected: bool = False  # in the lineup from the start (the list export writes this column)


@dataclass
class ParseResult:
    movies: list[ParsedMovie]
    raters: list[str]
    skipped: list[str]  # human-readable reasons, one per skipped row
    ignored_columns: list[str]
    clamped: int = 0  # ratings pulled into 1..10
    selected: list[str] = field(default_factory=list)  # filled in once loaded: titles selected
    not_selected: list[str] = field(default_factory=list)  # marked selected but didn't fit


class ImportError_(ValueError):
    """The upload as a whole can't be read (wrong format, no title column...)."""


def to_minutes(value):
    """Reads 2h 15m, 2:15, 2:15:00, 135, 135 min, or 2.25 (hours). None if unreadable."""
    s = str(value or "").strip().lower()
    if not s:
        return None
    try:
        if ":" in s:
            parts = [float(p) for p in s.split(":")] + [0]
            hours = parts[0] + parts[1] / 60 + parts[2] / 3600
        elif re.search(r"\d\s*(h|m)", s):
            h = re.search(r"([\d.]+)\s*h", s)
            m = re.search(r"([\d.]+)\s*m", s)
            hours = (float(h[1]) if h else 0) + (float(m[1]) / 60 if m else 0)
        else:
            n = float(s)
            hours = n / 60 if n > 10 else n  # over 10 must be minutes
    except ValueError:
        return None
    minutes = round(hours * 60)
    return minutes if minutes > 0 else None


def to_rating(value):
    """Returns (rating or None, was_clamped)."""
    s = str(value or "").strip()
    try:
        n = float(s)
    except ValueError:
        return None, False
    if n != n:  # NaN
        return None, False
    clamped = min(max(n, RATING_MIN), RATING_MAX)
    return clamped, clamped != n


def _to_int(value):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _header_key(name):
    return re.sub(r"[^a-z0-9 ]", "", str(name).strip().lower()).strip()


def read_rows(data, filename=""):
    """Bytes or text from a file or paste -> list of rows (lists of strings)."""
    if isinstance(data, bytes) and (filename.lower().endswith(".xlsx") or data[:2] == b"PK"):
        return _read_xlsx(data)
    if isinstance(data, bytes):
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                data = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
    text = data.lstrip("\ufeff")
    first = text.split("\n", 1)[0]
    delimiter = "\t" if "\t" in first else ","
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def _read_xlsx(data):
    try:
        from openpyxl import load_workbook
    except ImportError:  # pragma: no cover
        raise ImportError_("Excel files need openpyxl installed.")
    try:
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
    except Exception as exc:  # openpyxl raises many kinds
        raise ImportError_(f"Couldn't read that Excel file ({exc.__class__.__name__}).")
    return [["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)]


def parse(data, filename=""):
    rows = read_rows(data, filename)
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise ImportError_("The upload is empty.")

    headers, seen = [], {}
    for h in (str(h).strip() for h in rows[0]):
        seen[h] = seen.get(h, 0) + 1
        headers.append(f"{h} ({seen[h]})" if h and seen[h] > 1 else h)
    body = [r + [""] * (len(headers) - len(r)) for r in rows[1:]]

    known, maybe_raters, ignored = {}, [], []
    for i, h in enumerate(headers):
        name = KNOWN_COLUMNS.get(_header_key(h))
        if name and name not in known:
            known[name] = i
        elif _header_key(h) in NOT_RATERS:
            ignored.append(h)
        elif h:
            maybe_raters.append(i)
    if "title" not in known:
        raise ImportError_("No movie column found. Name one column “movie”.")
    if "runtime" not in known:
        raise ImportError_("No runtime column found. Name one column “runtime”.")

    # A rater column is any other column with at least one number in it.
    raters = []
    for i in maybe_raters:
        if any(to_rating(r[i])[0] is not None for r in body):
            raters.append(i)
        else:
            ignored.append(headers[i])

    def cell(row, name):
        return str(row[known[name]]).strip() if name in known else ""

    movies, skipped, clamped = [], [], 0
    for n, row in enumerate(body, start=2):
        title = cell(row, "title")
        if not title:
            if any(str(c).strip() for c in row):
                skipped.append(f"Row {n}: no title")
            continue
        minutes = to_minutes(cell(row, "runtime"))
        if minutes is None:
            skipped.append(f"{title}: no readable runtime")
            continue
        ratings = {}
        for i in raters:
            value, was_clamped = to_rating(row[i])
            if value is not None:
                ratings[headers[i]] = value
                clamped += was_clamped
        movies.append(ParsedMovie(
            title=title,
            runtime_minutes=minutes,
            franchise=cell(row, "franchise"),
            franchise_order=_to_int(cell(row, "franchise_order")),
            franchise_limit=_to_int(cell(row, "franchise_limit")),
            image=cell(row, "image"),
            blurb=cell(row, "blurb"),
            ratings=ratings,
            selected=cell(row, "selected").lower() in SELECTED_YES,
        ))

    if not movies:
        raise ImportError_("No movies could be read. " + "; ".join(skipped[:5]))
    return ParseResult(movies, [headers[i] for i in raters], skipped, ignored, clamped)
