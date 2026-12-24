import io

import pytest

from rooms.importer import ImportError_, parse, to_minutes, to_rating

CSV = """movie,runtime,franchise,franchise_order,Alice,Bob,image,blurb,trailer
Shrek,90,Shrek,1,8,11,https://img/shrek.jpg,Ogre.,https://youtu.be/x
Shrek 2,1h 33m,Shrek,2,7.5,idk,,,
No Runtime,,,,5,5,,,
,,,,,,,,
Unrated,2:00,,,,,,,
"""


@pytest.mark.parametrize(
    "value, minutes",
    [("135", 135), ("2h 15m", 135), ("2:15", 135), ("2:15:00", 135), ("135 min", 135),
     ("2.25", 135), ("90m", 90), ("", None), ("soon", None), ("0", None)],
)
def test_to_minutes(value, minutes):
    assert to_minutes(value) == minutes


@pytest.mark.parametrize(
    "value, expected",
    [("7", (7.0, False)), ("7.5", (7.5, False)), ("0", (1.0, True)), ("11", (10.0, True)),
     ("-3", (1.0, True)), ("idk", (None, False)), ("", (None, False)), ("nan", (None, False))],
)
def test_to_rating_clamps_and_blanks(value, expected):
    assert to_rating(value) == expected


def test_parse_csv():
    r = parse(CSV)
    assert [m.title for m in r.movies] == ["Shrek", "Shrek 2", "Unrated"]
    assert r.raters == ["Alice", "Bob"]
    shrek, shrek2, unrated = r.movies
    assert shrek.runtime_minutes == 90 and shrek.franchise_order == 1
    assert shrek.ratings == {"Alice": 8.0, "Bob": 10.0}
    assert shrek.image == "https://img/shrek.jpg"
    assert "trailer" in r.ignored_columns  # trailers aren't supported
    assert shrek2.runtime_minutes == 93 and shrek2.ratings == {"Alice": 7.5}
    assert unrated.ratings == {}
    assert r.clamped == 1
    assert r.skipped == ["No Runtime: no readable runtime"]


def test_parse_pasted_tabs_and_old_sheet_columns():
    pasted = "Movie\tRuntime\tColumn 1\tAlice\tName\tTotal\tRank\tID\nCoco\t105\t\t9\t\t9\t1\t7\n"
    r = parse(pasted)
    assert r.raters == ["Alice"]
    assert set(r.ignored_columns) == {"Column 1", "Name", "Total", "Rank", "ID"}
    assert r.movies[0].ratings == {"Alice": 9.0}


def test_parse_bytes_with_bom_and_cp1252():
    assert parse("\ufeffmovie,runtime\nCoco,105\n".encode("utf-8")).movies[0].title == "Coco"
    assert parse("movie,runtime\nMockingjay \u2013 Part 1,123\n".encode("cp1252")).movies[0].title == (
        "Mockingjay \u2013 Part 1"
    )


def test_parse_xlsx():
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Movie", "Runtime", "Alice"])
    ws.append(["Coco", 105, 9])
    buf = io.BytesIO()
    wb.save(buf)
    r = parse(buf.getvalue(), "movies.xlsx")
    assert r.movies[0].title == "Coco" and r.movies[0].ratings == {"Alice": 9.0}


def test_duplicate_headers_stay_separate():
    r = parse("movie,runtime,Sam,Sam\nCoco,105,4,8\n")
    assert r.raters == ["Sam", "Sam (2)"]
    assert r.movies[0].ratings == {"Sam": 4.0, "Sam (2)": 8.0}


@pytest.mark.parametrize(
    "data, message",
    [("", "empty"), ("title\nCoco\n", "runtime"), ("runtime\n90\n", "movie column"),
     ("movie,runtime\nCoco,\n", "No movies could be read")],
)
def test_parse_errors(data, message):
    with pytest.raises(ImportError_, match=message):
        parse(data)
