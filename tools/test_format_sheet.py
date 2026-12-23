import csv

from tools.format_sheet import convert, guess_franchises, main, split_title


def test_split_title():
    assert split_title("Shrek") == ("Shrek", None)
    assert split_title("Shrek 2") == ("Shrek", 2)
    assert split_title("Shrek the Third") == ("Shrek", 3)
    assert split_title("Jumanji: The Next Level (2019)") == ("Jumanji", None)
    assert split_title("Mockingjay \u2013 Part 1") == ("Mockingjay", None)
    assert split_title("Rocky IV") == ("Rocky", 4)
    assert split_title("Kung Fu Panda 3") == ("Kung Fu Panda", 3)


def test_guess_franchises_orders_series():
    titles = [
        "Shrek the Third", "Coco", "Shrek", "Shrek 2",
        "Harry Potter and the Philosopher's Stone", "Harry Potter and the Chamber of Secrets",
        "The Dark Crystal", "The Dark Knight",  # share only "The Dark": not a series
        "Sharknado", "Sharknado: The 4th Awakens", "Sharknado 2: The Second One",
    ]
    g = guess_franchises(titles)
    assert g[2] == ("Shrek", 1) and g[3] == ("Shrek", 2) and g[0] == ("Shrek", 3)
    assert g[4][0] == g[5][0] == "Harry Potter"
    assert 1 not in g and 6 not in g and 7 not in g
    assert [g[i] for i in (8, 10, 9)] == [("Sharknado", 1), ("Sharknado", 2), ("Sharknado", 3)]


def test_convert_drops_bookkeeping_and_warns():
    rows = [
        ["Movie", "Runtime", "Column 1", "Alice", "Bob", "Name", "Column 2", "Total", "Rank", "ID"],
        ["Shrek", "90", "", "8", "7", "", "", "7.5", "1", "1"],
        ["Shrek 2", "", "", "", "", "", "", "", "", "2"],
        ["", "", "", "", "", "", "", "", "", ""],
    ]
    out, warnings = convert(rows)
    assert out[0] == ["movie", "runtime", "franchise", "franchise_order", "franchise_limit", "Alice", "Bob",
                      "image", "blurb", "trailer"]
    assert out[1] == ["Shrek", "90", "Shrek", 1, "", "8", "7", "", "", ""]
    assert out[2][:4] == ["Shrek 2", "", "Shrek", 2]
    assert warnings == ["Shrek 2: no runtime", "Shrek 2: no ratings"]


def test_main_round_trips_through_importer(tmp_path):
    from rooms.importer import parse

    src = tmp_path / "old.csv"
    src.write_text("Movie,Runtime,Alice,Total,Rank\nCoco,105,9,9,1\nUp,96,8,8,2\n", encoding="utf-8")
    dest = tmp_path / "new.csv"
    main([str(src), str(dest)])
    rows = list(csv.reader(dest.open(encoding="utf-8")))
    assert rows[0][:6] == ["movie", "runtime", "franchise", "franchise_order", "franchise_limit", "Alice"]
    result = parse(dest.read_bytes(), "new.csv")
    assert [m.title for m in result.movies] == ["Coco", "Up"] and result.raters == ["Alice"]


def test_convert_carries_image_blurb_trailer():
    rows = [
        ["Movie", "Runtime", "Alice", "Total", "image", "blurb", "trailer"],
        ["Coco", "105", "9", "9", "https://img/coco.jpg", "A boy, a guitar.", "https://youtu.be/c"],
    ]
    out, _ = convert(rows)
    assert out[0][-4:] == ["Alice", "image", "blurb", "trailer"]
    assert out[1][-3:] == ["https://img/coco.jpg", "A boy, a guitar.", "https://youtu.be/c"]


def test_leading_the_joins_series():
    g = guess_franchises(["The Transformers: The Movie", "Transformers", "Transformers: Dark of the Moon", "Coco"])
    assert g[0][0] == g[1][0] == g[2][0] == "Transformers"
    assert g[1][1] == 1 and 3 not in g


def test_convert_carries_franchise_limit():
    rows = [
        ["Movie", "Runtime", "franchise_limit", "Alice"],
        ["Shrek", "90", "1", "8"],
        ["Shrek 2", "93", "", "7"],
    ]
    out, _ = convert(rows)
    assert out[0][4:6] == ["franchise_limit", "Alice"]  # not mistaken for a person
    assert [r[4] for r in out[1:]] == ["1", ""]


def test_rebuild_keeps_hand_fixed_franchises(tmp_path):
    src = tmp_path / "old.csv"
    src.write_text("Movie,Runtime,Alice\nBatman Begins,140,9\nThe Dark Knight,152,10\nCoco,105,8\n", encoding="utf-8")
    dest = tmp_path / "new.csv"
    main([str(src), str(dest)])
    rows = list(csv.reader(dest.open(encoding="utf-8")))
    rows[1][2:5] = ["Dark Knight Trilogy", "1", ""]
    rows[2][2:5] = ["Dark Knight Trilogy", "2", "1"]
    csv.writer(dest.open("w", encoding="utf-8", newline="")).writerows(rows)

    src.write_text(src.read_text(encoding="utf-8") + "Up,96,7\n", encoding="utf-8")
    main([str(src), str(dest)])
    rows = list(csv.reader(dest.open(encoding="utf-8")))
    assert [r[:5] for r in rows[1:]] == [
        ["Batman Begins", "140", "Dark Knight Trilogy", "1", ""],
        ["The Dark Knight", "152", "Dark Knight Trilogy", "2", "1"],
        ["Coco", "105", "", "", ""],
        ["Up", "96", "", "", ""],
    ]
    main([str(src), str(dest), "--fresh"])
    rows = list(csv.reader(dest.open(encoding="utf-8")))
    assert rows[1][2] == ""  # guesses again
