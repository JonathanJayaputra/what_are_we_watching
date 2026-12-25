from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from rooms import night
from rooms.importer import parse
from rooms.models import SERVER_BOOT, Member, Pick, Room
from rooms.services import load_movies, ranked_movies

SHEET = "movie,runtime,Alice\nCoco,100,9\nUp,90,7\nShrek,90,6\n"


@pytest.fixture
def setup(client, django_user_model):
    host = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    room = Room.objects.create(code="ABCD", host=host, settings={
        "draw_method": "best", "cycle_animation": False, "show_on": "everyone", "time_hours": 3,
    })
    load_movies(room, parse(SHEET), "m.csv")
    phone = client.__class__()
    phone.post(reverse("join_name", args=[room.code]), {"name": "Sam"})
    Member.objects.update(connections=1, server_boot=SERVER_BOOT)  # as if their socket were open
    client.force_login(host)
    return room, client, phone


@pytest.mark.django_db
def test_a_whole_night(setup, monkeypatch):
    room, host, phone = setup
    sent = []
    monkeypatch.setattr("rooms.views.notify", lambda r, event: sent.append(event))

    html = host.get(reverse("host_room", args=[room.code])).content.decode()
    assert "start the show" in html
    host.post(reverse("host_start", args=[room.code]))
    room.refresh_from_db()
    assert room.phase == Room.DRAWING and sent == ["phase"]
    assert host.post(reverse("upload_movies", args=[room.code]), {"pasted": SHEET}).status_code == 409

    html = phone.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert "Coco" in html and "0/2 voted" in html  # Sam + the host screen
    phone.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"})
    html = host.post(reverse("host_vote", args=[room.code]), {"yes": "1"}).content.decode()
    assert "Locking in" in html  # the main screen

    # lock-in runs out: the next look at the stage decides it
    Pick.objects.update(lockin_ends_at=timezone.now() - timedelta(seconds=1))
    html = phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert 'data-text="thank you for voting"' in html and "No.1" not in html  # nothing else under the title
    html = host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert 'data-word="IN"' in html and "2 yes" in html and "Sam" not in html.split('data-word="IN"')[1].split("</section>")[0]

    # 80 minutes left and everything else runs 90: the night ends
    html = host.post(reverse("host_next", args=[room.code])).content.decode()
    room.refresh_from_db()
    assert room.phase == Room.DONE and sent[-1] == "phase"
    assert "Now showing" in html
    assert "Coco" in phone.get(reverse("joiner_room", args=[room.code])).content.decode()


@pytest.mark.django_db
def test_late_joiner_waits_and_strangers_cannot_vote(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    late = phone.__class__()
    late.post(reverse("join_name", args=[room.code]), {"name": "Late"})
    html = late.get(reverse("joiner_room", args=[room.code])).content.decode()
    assert "vote on the next one" in html
    html = late.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"}).content.decode()
    assert "joined after this movie was drawn" in html
    stranger = phone.__class__()
    assert stranger.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"}).status_code == 403


@pytest.mark.django_db
def test_end_the_night_early_and_skip(setup):
    room, host, phone = setup
    room.settings = {**room.settings, "time_hours": 10}
    room.save()
    host.post(reverse("host_start", args=[room.code]))
    html = host.post(reverse("host_override", args=["ABCD", "skip"])).content.decode()
    assert "Up" in html  # Coco skipped, next best drawn
    host.post(reverse("host_end", args=[room.code]))
    room.refresh_from_db()
    assert room.phase == Room.DONE
    assert list(Pick.objects.values_list("status", flat=True)) == ["skipped", "skipped"]


@pytest.mark.django_db
def test_phase_endpoint(setup):
    room, host, phone = setup
    assert phone.get(reverse("room_phase", args=["abcd"])).json() == {"phase": "lobby"}
    host.post(reverse("host_start", args=[room.code]))
    assert phone.get(reverse("room_phase", args=["ABCD"])).json() == {"phase": "drawing"}
    assert phone.get(reverse("room_phase", args=["ZZZZ"])).status_code == 404


@pytest.mark.django_db
def test_downloads_new_night_and_close(setup):
    import csv, io
    room, host, phone = setup
    room.settings = {**room.settings, "time_hours": 10}
    room.save()
    host.post(reverse("host_start", args=[room.code]))
    phone.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"})
    host.post(reverse("host_override", args=[room.code, "accept"]))
    host.post(reverse("host_next", args=[room.code]))
    host.post(reverse("host_override", args=[room.code, "reject"]))
    host.post(reverse("host_end", args=[room.code]))

    html = host.get(reverse("host_room", args=[room.code])).content.decode()
    assert "download selected" in html and "reset room" in html

    def rows(kind):
        r = host.get(reverse("host_download", args=[room.code, kind]))
        assert r["Content-Type"].startswith("text/csv") and "attachment" in r["Content-Disposition"]
        return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))

    assert rows("lineup") == [{"#": "1", "movie": "Coco", "runtime (min)": "100", "starts after": "0:00", "franchise": ""}]
    history = rows("history")
    assert [(h["movie"], h["result"], h["decided by"], h["voted yes"]) for h in history] == [
        ("Coco", "in the lineup", "host", "Sam"), ("Up", "rejected", "host", "")]
    room.settings = {**room.settings, "secret_ballot": True}
    room.save()
    assert rows("history")[0]["voted yes"] == "" and rows("history")[0]["yes"] == "1"
    assert host.get(reverse("host_download", args=[room.code, "secrets"])).status_code == 404
    assert phone.get(reverse("host_download", args=[room.code, "lineup"])).status_code == 302  # host only

    host.post(reverse("host_new_night", args=[room.code]))
    room.refresh_from_db()
    assert room.phase == Room.LOBBY and not Pick.objects.exists() and room.movies.count() == 3

    host.post(reverse("close_room", args=[room.code]))
    room.refresh_from_db()
    assert room.closed_at is not None
    assert phone.get(reverse("joiner_room", args=[room.code])).status_code == 404
    assert "ABCD" not in host.get(reverse("create_room")).content.decode()


@pytest.mark.django_db
def test_host_pause_toggles(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    html = host.post(reverse("host_pause", args=[room.code])).content.decode()
    assert "resume timer" in html and "Voting is paused" in html
    assert "text-smoke\">paused</span>" in phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert "pause timer" in host.post(reverse("host_pause", args=[room.code])).content.decode()
    assert phone.post(reverse("host_pause", args=[room.code])).status_code == 302  # host only


@pytest.mark.django_db
def test_details_panel_only_when_shown(setup):
    room, host, phone = setup
    from rooms.models import Movie
    Movie.objects.update(blurb="A boy and a guitar.")
    host.post(reverse("host_start", args=[room.code]))
    assert "A boy and a guitar." in host.get(reverse("host_stage", args=[room.code])).content.decode()
    room.settings = {**room.settings, "show_on": "host"}
    room.save()
    html = phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert "about the movie" not in html and "A boy and a guitar." not in html


@pytest.mark.django_db
def test_joiner_pitch(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    assert "stop the clock" in phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    html = phone.post(reverse("joiner_pitch", args=[room.code])).content.decode()
    assert "That's all" in html and "stop the clock" not in html and '"done": "1"' in html
    html = host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert "end the pitch" in html and "Sam is pitching" in html and "Voting is paused" in html
    assert "pause timer" in html
    host.post(reverse("host_pitch_pause", args=[room.code]))
    html = host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert "resume timer" in html and 'data-pitch-paused="1"' in html
    assert "text-smoke\">paused</span>" in phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    host.post(reverse("host_pitch_pause", args=[room.code]))
    assert 'data-pitch-paused=""' in host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert "pitching right now" in phone.post(reverse("joiner_pitch", args=[room.code])).content.decode()
    html = phone.post(reverse("joiner_pitch", args=[room.code]), {"done": "1"}).content.decode()  # finished early
    assert "That's all" not in html and "text-smoke\">paused</span>" not in html
    assert "is pitching" not in host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert "not pitching" in phone.post(reverse("joiner_pitch", args=[room.code]), {"done": "1"}).content.decode()


@pytest.mark.django_db
def test_main_screen_verdict_and_short_names(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    phone.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"})
    host.post(reverse("host_vote", args=[room.code]), {"yes": "1"})
    Pick.objects.update(lockin_ends_at=timezone.now() - timedelta(seconds=1))
    html = host.get(reverse("host_stage", args=[room.code])).content.decode()
    # 80 minutes left and nothing that short: the arrow ends the night by itself once IN has shown
    assert "Has been voted IN" in html and 'aria-label="Nothing left to draw: to the lineup"' in html
    assert 'x-data="autoEnd"' in html
    movie = Pick.objects.get().movie
    assert f"{movie.runtime_minutes} minutes" in html
    room.members.update(name="Samantha")
    html = host.get(reverse("host_people", args=[room.code]) + "?tv=1").content.decode()
    assert ">Sama</li>" in html and "in room" in html


@pytest.mark.django_db
def test_phone_thanks_after_the_vote_and_lineup_waits_for_the_reveal(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    html = phone.post(reverse("joiner_vote", args=[room.code]), {"yes": "1"}).content.decode()
    assert "thank you for voting" not in html  # still voting: buttons stay, no thank-you yet
    host.post(reverse("host_vote", args=[room.code]), {"yes": "1"})
    Pick.objects.update(lockin_ends_at=timezone.now() - timedelta(seconds=1))
    html = phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert 'data-text="thank you for voting"' in html and "voted IN" not in html and "voted OUT" not in html
    # just decided: the new movie waits out the main screen's verdict before joining the lineup
    lineup = lambda html: html.split('aria-label="Tonight')[1].split("</ol>")[0]
    for html in (html, host.get(reverse("host_stage", args=[room.code])).content.decode()):
        assert 'x-data="lineupEntry" data-volatile=' in lineup(html) and Pick.objects.get().movie.title in lineup(html)
    # the phone's lineup total switches from 0 to 1 movie as it joins, then just says 1
    html = phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert "0 movies" in html and "1 movie" in html
    # past the estimate it's still sent as joining (a main screen that heard late waits for its
    # own IN), with nothing left to wait for; after a minute it's an ordinary row
    Pick.objects.update(decided_at=timezone.now() - timedelta(seconds=10))
    html = host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert 'x-data="lineupEntry" data-volatile="0.00"' in lineup(html)
    Pick.objects.update(decided_at=timezone.now() - timedelta(seconds=61))
    html = phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    assert "0 movies" not in html and "1 movie · " in html
    html = host.get(reverse("host_stage", args=[room.code])).content.decode()
    assert 'x-data="lineupEntry" data-volatile' not in lineup(html)


@pytest.mark.django_db
def test_title_hidden_until_the_cycle_has_played(setup):
    room, host, phone = setup
    room.settings = {**room.settings, "cycle_animation": True}
    room.save()
    host.post(reverse("host_start", args=[room.code]))
    if Pick.objects.get().reel:  # needs other movies to cut through
        assert 'style="display: none"' in phone.get(reverse("joiner_stage", args=[room.code])).content.decode()
    Pick.objects.update(reveal_at=timezone.now() - timedelta(seconds=1))
    assert 'style="display: none"' not in phone.get(reverse("joiner_stage", args=[room.code])).content.decode()


@pytest.mark.django_db
def test_preselect_in_the_lobby_and_reset_keeping_the_lineup(setup):
    room, host, phone = setup
    up = room.movies.get(title="Up")
    html = host.post(reverse("preselect_movie", args=[room.code, up.pk])).content.decode()
    # Up selected: 90 minutes left, so Coco (100) can't be drawn and is greyed
    assert "1 selected (1h 30m)" in html and 'aria-pressed="true"' in html
    assert "1 movie available (from 3)" in html and html.count("text-paper/35") == 1
    voter = phone.get(reverse("joiner_movie_list", args=[room.code])).content.decode()
    assert "selected" in voter and "movieSort(['sheet', 'title', 'runtime'])" in voter and 'data-runtime="90"' in voter
    host.post(reverse("host_start", args=[room.code]))
    pick = night.current_pick(room)
    assert pick.movie.title == "Shrek" and [m.title for m in night.lineup(room)] == ["Up"]  # Coco no longer fits
    host.post(reverse("host_end", args=[room.code]))
    html = host.get(reverse("host_room", args=[room.code])).content.decode()
    assert "reset, import" in html and "close room" in html
    host.post(reverse("host_new_night", args=[room.code]), {"keep_lineup": "1"})
    room.refresh_from_db()
    assert room.phase == Room.LOBBY and [m.title for m in night.lineup(room)] == ["Up"]
    host.post(reverse("host_new_night", args=[room.code]))
    assert night.lineup(room) == []
    # Taking a preselected movie off the list takes it out of the lineup too
    host.post(reverse("preselect_movie", args=[room.code, up.pk]))
    host.post(reverse("remove_movie", args=[room.code, up.pk]))
    assert night.lineup(room) == []


@pytest.mark.django_db
def test_export_the_list_and_load_it_back_with_the_selection(setup):
    room, host, phone = setup
    up = room.movies.get(title="Up")
    host.post(reverse("preselect_movie", args=[room.code, up.pk]))
    csv_text = host.get(reverse("host_download", args=[room.code, "list"])).content.decode("utf-8-sig")
    lines = csv_text.strip().splitlines()
    assert lines[0] == "movie,runtime,franchise,franchise order,franchise limit,image,blurb,Alice,selected"
    assert lines[2] == "Up,90,,,,,,7,yes" and lines[1].endswith(",9,")
    # Deselect all, then load the export back: Up is selected again, ratings intact
    html = host.post(reverse("deselect_all", args=[room.code])).content.decode()
    assert "selected (" not in html and night.lineup(room) == []
    html = host.post(reverse("upload_movies", args=[room.code]), {"pasted": csv_text}).content.decode()
    assert "Selected 1 from the sheet" in html and "1 selected (1h 30m)" in html
    assert [m.title for m in night.lineup(room)] == ["Up"]
    assert room.raters.get().name == "Alice"  # "selected" isn't taken for a rater column
    assert 'x-data="movieSort()"' in html and 'data-title="up"' in html


@pytest.mark.django_db
def test_a_selected_column_that_runs_out_of_time(setup):
    room, host, phone = setup
    sheet = "movie,runtime,selected\nCoco,100,yes\nUp,90,x\nShrek,90,no\n"
    html = host.post(reverse("upload_movies", args=[room.code]), {"pasted": sheet}).content.decode()
    assert "Selected 1 from the sheet" in html and "Not enough time to select Up." in html


@pytest.mark.django_db
def test_ending_the_night_from_the_main_screen_answers_with_the_stage(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    html = host.post(reverse("host_end", args=[room.code]), HTTP_HX_REQUEST="true").content.decode()
    room.refresh_from_db()
    assert room.phase == Room.DONE
    assert 'data-phase="done"' in html and "Now showing" in html and "collapse-away" in html and "data-end-key" in html
    # A page opened after the end hides the folding controls (data-loaded-phase)
    assert 'data-loaded-phase="done"' in host.get(reverse("host_room", args=[room.code])).content.decode()


@pytest.mark.django_db
def test_no_pause_while_cycling_and_the_score_shows(setup):
    room, host, phone = setup
    room.settings = {**room.settings, "cycle_animation": True}
    room.save()
    host.post(reverse("host_start", args=[room.code]))  # cycling: voting hasn't opened
    html = host.post(reverse("host_pause", args=[room.code])).content.decode()
    assert "Voting hasn&#x27;t opened yet." in html and "Voting is paused" not in html
    pick = night.current_pick(room)
    score = next(m for m in ranked_movies(room) if m.id == pick.movie_id).raw_score
    assert f"rated {score:.2f} out of 10" in html and f"width: {round(score * 10)}%" in html


@pytest.mark.django_db
def test_people_list_swaps_its_inside_on_the_main_screen(setup):
    room, host, phone = setup
    host.post(reverse("host_start", args=[room.code]))
    html = host.get(reverse("host_room", args=[room.code])).content.decode()
    # inside #stage (hx-swap="outerHTML"), so the list and its remove buttons must set their own
    assert 'id="people" hx-get="/room/ABCD/people/" hx-swap="innerHTML"' in html
    assert 'hx-target="#people" hx-swap="innerHTML"' in html
    member = Member.objects.get(name="Sam")
    out = host.post(reverse("remove_member", args=[room.code, member.pk])).content.decode()
    assert "Sam" not in out and not Member.objects.filter(pk=member.pk).exists()
