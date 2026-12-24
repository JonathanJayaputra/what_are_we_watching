import random
from datetime import timedelta

import pytest
from django.utils import timezone

from rooms import night
from rooms.importer import parse
from rooms.models import SERVER_BOOT, Member, Pick, Room
from rooms.services import load_movies

SHEET = (
    "movie,runtime,franchise,franchise_order,Alice,Bob\n"
    "Coco,100,,,9,8\n"
    "Up,90,,,7,7\n"
    "Shrek,90,Shrek,1,6,5\n"
    "Shrek 2,90,Shrek,2,8,6\n"
    "Long,300,,,10,10\n"
)


@pytest.fixture
def room(django_user_model):
    host = django_user_model.objects.create_user("host", password="pw-for-tests-only")
    room = Room.objects.create(code="ABCD", host=host, settings={
        "draw_method": "best", "time_hours": 4, "cycle_animation": False, "lockin_seconds": 5,
        "vote_seconds": 30, "show_on": "host",
    })
    load_movies(room, parse(SHEET), "m.csv")
    return room


def here(room, name):
    return Member.objects.create(room=room, name=name, connections=1, server_boot=SERVER_BOOT)


def later(seconds):
    return timezone.now() + timedelta(seconds=seconds)


@pytest.mark.django_db
def test_start_draws_best_that_fits_and_records_voters(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    Member.objects.create(room=room, name="Away")  # not connected: not a voter
    pick = night.start(room)
    room.refresh_from_db()
    assert room.phase == Room.DRAWING
    assert pick.movie.title == "Coco"  # "Long" scores higher but runs 300 of the 240 minutes
    assert sorted(pick.voters) == sorted([alice.pk, bob.pk]) and not pick.host_votes
    with pytest.raises(night.NotNow):
        night.draw_next(room)  # still voting


@pytest.mark.django_db
def test_vote_pass_rule_lockin_and_timeout(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    night.cast_vote(pick, alice, True)
    pick.refresh_from_db()
    assert pick.lockin_ends_at is None and pick.status == Pick.VOTING
    night.cast_vote(pick, bob, False)  # everyone voted: lock-in starts
    pick.refresh_from_db()
    assert pick.lockin_ends_at is not None
    lockin = pick.lockin_ends_at
    night.cast_vote(pick, bob, True)  # changing a vote doesn't restart it
    pick.refresh_from_db()
    assert pick.lockin_ends_at == lockin and pick.status == Pick.VOTING
    assert night.resolve_due(pick, later(6))
    assert pick.status == Pick.PASSED  # 2 yes of 2

    nxt = night.draw_next(room)
    night.cast_vote(nxt, alice, True)
    night.cast_vote(nxt, bob, False)  # 1 of 2 = 50%: passes at the default 50%
    nxt.refresh_from_db()
    night.resolve_due(nxt, later(6))
    assert nxt.status == Pick.PASSED


@pytest.mark.django_db
def test_timeout_without_votes_fails_and_late_joiners_wait(room):
    pick = night.start(room)
    late = here(room, "Late")
    with pytest.raises(night.NotNow):
        night.cast_vote(pick, late, True)
    assert not night.resolve_due(pick, later(10))
    assert night.resolve_due(pick, later(31))
    assert pick.status == Pick.REJECTED and not pick.returned  # discarded by default
    with pytest.raises(night.NotNow):
        night.cast_vote(pick, late, True)


@pytest.mark.django_db
def test_rejected_return_and_veto(room):
    room.settings = {**room.settings, "rejected": "return", "veto": True}
    room.save()
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    night.cast_vote(pick, alice, True)
    night.cast_vote(pick, bob, False)
    pick.refresh_from_db()
    night.resolve_due(pick, later(6))
    assert pick.status == Pick.REJECTED and pick.returned  # veto: one No sinks it
    assert pick.movie in night.candidates(room)  # back in the pool


@pytest.mark.django_db
def test_time_budget_franchises_and_end_of_night(room):
    room.settings = {**room.settings, "time_hours": 3, "franchise_starts": {"Shrek": True}}
    room.save()
    titles = []
    while True:
        pick = night.draw_next(room) if titles else night.start(room)
        if pick is None:
            break
        titles.append(pick.movie.title)
        night.override(pick, "accept")
    # 180 min: Coco (100) then the best that fits in 80... none (all 90+)
    assert titles == ["Coco"]
    room.refresh_from_db()
    assert room.phase == Room.DONE
    assert "Shrek 2" not in [m.title for m in night.candidates(room)]


@pytest.mark.django_db
def test_from_start_offers_shrek_1_first(room):
    room.settings = {**room.settings, "franchise_starts": {"Shrek": True}, "time_hours": 20}
    room.save()
    titles = [m.title for m in night.candidates(room)]
    assert "Shrek" in titles and "Shrek 2" not in titles


@pytest.mark.django_db
def test_host_overrides(room):
    pick = night.start(room)
    nxt = night.override(pick, "skip")
    pick.refresh_from_db()
    assert pick.status == Pick.SKIPPED and pick.decided_by_host
    assert nxt.movie != pick.movie and pick.movie not in night.candidates(room)  # set aside for the night
    night.override(nxt, "reject")
    night.override(nxt, "accept")  # host changed their mind
    nxt.refresh_from_db()
    assert nxt.status == Pick.PASSED
    with pytest.raises(night.NotNow):
        night.override(pick, "accept")  # not the latest


@pytest.mark.django_db
def test_host_screen_votes_in_individual_mode(room):
    room.settings = {**room.settings, "show_on": "everyone"}
    room.save()
    pick = night.start(room)
    assert pick.host_votes and night.expected_votes(pick) == 1
    night.cast_vote(pick, None, True)
    pick.refresh_from_db()
    assert pick.lockin_ends_at is not None


@pytest.mark.django_db
def test_cycle_animation_delays_voting(room):
    room.settings = {**room.settings, "cycle_animation": True}
    room.save()
    alice = here(room, "Alice")
    pick = night.start(room)
    with pytest.raises(night.NotNow):
        night.cast_vote(pick, alice, True, now=timezone.now())
    night.cast_vote(pick, alice, True, now=later(night.CYCLE_SECONDS + 0.1))


@pytest.mark.django_db
def test_lineup_puts_series_in_order(room):
    room.settings = {**room.settings, "time_hours": 20, "draw_method": "random"}
    room.save()
    order = ["Shrek 2", "Coco", "Shrek"]
    night.start(room)
    Pick.objects.all().delete()
    for i, title in enumerate(order, 1):
        Pick.objects.create(room=room, movie=room.movies.get(title=title), number=i, status=Pick.PASSED,
                            reveal_at=timezone.now(), vote_ends_at=timezone.now())
    assert [m.title for m in night.lineup(room)] == ["Shrek", "Coco", "Shrek 2"]
    room.settings = {**room.settings, "series_in_order": False}
    room.save()
    assert [m.title for m in night.lineup(room)] == order


def test_passes():
    opts = {"pass_percent": 50, "veto": False}
    assert night.passes(1, 1, opts) and not night.passes(0, 0, opts) and not night.passes(1, 2, opts)
    assert not night.passes(3, 1, {**opts, "veto": True})


@pytest.mark.django_db
def test_pause_freezes_the_clock(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    t0 = timezone.now()
    night.pause(pick, now=t0 + timedelta(seconds=10))
    pick.refresh_from_db()
    assert not night.resolve_due(pick, t0 + timedelta(seconds=300))  # long past 30 s: still open
    night.cast_vote(pick, alice, True, now=t0 + timedelta(seconds=40))
    night.cast_vote(pick, bob, True, now=t0 + timedelta(seconds=50))  # everyone: lock-in waits too
    pick = night.resume(pick, now=t0 + timedelta(seconds=110))  # paused for 100 s
    assert pick.paused_at is None
    assert abs((pick.vote_ends_at - pick.created_at).total_seconds() - 130) < 1
    assert abs((pick.lockin_ends_at - (t0 + timedelta(seconds=110))).total_seconds() - 5) < 1
    assert not night.resolve_due(pick, t0 + timedelta(seconds=113))
    assert night.resolve_due(pick, t0 + timedelta(seconds=116)) and pick.status == Pick.PASSED
    with pytest.raises(night.NotNow):
        night.pause(pick)


@pytest.mark.django_db
def test_pitch_stops_the_clock_then_restarts_it(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    t0 = pick.created_at
    at = lambda s: t0 + timedelta(seconds=s)
    pick = night.pitch(pick, alice, now=at(10))
    assert pick.pitch_member == alice
    night.cast_vote(pick, bob, False, now=at(20))  # voting stays open during the pitch
    pick.refresh_from_db()
    assert not night.resolve_due(pick, at(35))  # still pitching
    with pytest.raises(night.NotNow, match="pitching right now"):
        night.pitch(pick, bob, now=at(30))
    assert night.resolve_due(pick, at(41))  # the pitch ended at 40: the clock restarts
    assert pick.paused_at is None and pick.pitch_ends_at is None and pick.status == Pick.VOTING
    assert abs((pick.vote_ends_at - t0).total_seconds() - 60) < 1  # 30 s vote + 30 s pitch
    with pytest.raises(night.NotNow, match="already pitched"):
        night.pitch(pick, alice, now=at(45))
    night.pitch(pick, bob, now=at(45))  # Bob still has his


@pytest.mark.django_db
def test_pitch_freezes_lockin_and_gives_it_back_in_full(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    t0 = pick.created_at
    at = lambda s: t0 + timedelta(seconds=s)
    night.cast_vote(pick, alice, True, now=at(5))
    pick = night.cast_vote(pick, bob, True, now=at(6))  # everyone: lock-in to 11
    pick = night.pitch(pick, bob, now=at(9))  # 2 s of lock-in left
    pick.refresh_from_db()
    assert not night.resolve_due(pick, at(20))
    night.cast_vote(pick, alice, False, now=at(30))  # changed her mind during the pitch
    pick.refresh_from_db()
    night.resolve_due(pick, at(39.5))
    assert abs((pick.lockin_ends_at - at(39)).total_seconds() - 5) < 0.1  # full 5 s again
    assert not night.resolve_due(pick, at(43))
    assert night.resolve_due(pick, at(44.5)) and pick.status == Pick.PASSED  # 1 yes, 1 no: 50% passes


@pytest.mark.django_db
def test_pitch_rules(room):
    alice = here(room, "Alice")
    pick = night.start(room)
    t0 = pick.created_at
    late = Member.objects.create(room=room, name="Late")
    with pytest.raises(night.NotNow, match="Only people voting"):
        night.pitch(pick, late, now=t0 + timedelta(seconds=5))
    night.pause(pick, now=t0 + timedelta(seconds=5))
    with pytest.raises(night.NotNow, match="paused"):
        night.pitch(pick, alice, now=t0 + timedelta(seconds=6))
    night.resume(pick, now=t0 + timedelta(seconds=7))
    room.settings = {**room.settings, "pitch_seconds": 0}
    room.save()
    with pytest.raises(night.NotNow, match="turned off"):
        night.pitch(pick, alice, now=t0 + timedelta(seconds=8))


@pytest.mark.django_db
def test_host_can_end_a_pitch_early(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    t0 = pick.created_at
    night.pitch(pick, alice, now=t0 + timedelta(seconds=10))
    pick = night.resume(pick, now=t0 + timedelta(seconds=15))  # host: "end the pitch"
    assert pick.pitch_ends_at is None and abs((pick.vote_ends_at - t0).total_seconds() - 35) < 1


@pytest.mark.django_db
def test_only_the_pitcher_ends_their_pitch(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    t0 = pick.created_at
    night.pitch(pick, alice, now=t0 + timedelta(seconds=10))
    with pytest.raises(night.NotNow, match="not pitching"):
        night.end_pitch(pick, bob, now=t0 + timedelta(seconds=12))
    pick = night.end_pitch(pick, alice, now=t0 + timedelta(seconds=14))
    assert pick.paused_at is None and abs((pick.vote_ends_at - t0).total_seconds() - 34) < 1


@pytest.mark.django_db
def test_host_pauses_a_pitch_and_it_carries_on_with_the_time_left(room):
    alice, bob = here(room, "Alice"), here(room, "Bob")
    pick = night.start(room)
    t0 = pick.created_at
    at = lambda s: t0 + timedelta(seconds=s)
    night.pitch(pick, alice, now=at(10))  # 30 s pitch: would end at 40
    pick = night.pause_pitch(pick, now=at(20))  # 20 s left
    assert not night.resolve_due(pick, at(60))  # paused: it doesn't run out
    pick = night.pause_pitch(pick, now=at(70))
    assert pick.pitch_paused_at is None and abs((pick.pitch_ends_at - at(90)).total_seconds()) < 0.1
    assert not night.resolve_due(pick, at(85))
    assert night.resolve_due(pick, at(91)) and pick.pitch_ends_at is None and pick.status == Pick.VOTING
    with pytest.raises(night.NotNow, match="No one is pitching"):
        night.pause_pitch(pick, now=at(92))


@pytest.mark.django_db
def test_a_paused_pitch_ended_early_clears_its_pause(room):
    alice = here(room, "Alice")
    pick = night.start(room)
    t0 = pick.created_at
    night.pitch(pick, alice, now=t0 + timedelta(seconds=10))
    night.pause_pitch(pick, now=t0 + timedelta(seconds=12))
    pick = night.end_pitch(pick, alice, now=t0 + timedelta(seconds=20))
    assert pick.pitch_paused_at is None and pick.paused_at is None


@pytest.mark.django_db
def test_nothing_left_once_every_movie_is_used_or_ruled_out(room):
    room.settings = {**room.settings, "time_hours": 3, "franchise_limits": {"Shrek": 1}}
    room.save()
    night.start(room)
    room.refresh_from_db()
    pick = night.current_pick(room)
    assert pick.movie.title == "Coco" and not night.nothing_left(room)  # still voting
    night.override(pick, "accept")  # 80 minutes left: nothing is that short
    assert night.nothing_left(room)
    assert night.draw_next(room) is None
    room.refresh_from_db()
    assert room.phase == Room.DONE and not night.nothing_left(room)


@pytest.mark.django_db
def test_preselected_movies_start_in_the_lineup_and_are_not_drawn(room):
    up = room.movies.get(title="Up")
    assert night.toggle_preselect(room, up) is True
    assert night.toggle_preselect(room, up) is False
    night.toggle_preselect(room, up)
    with pytest.raises(night.NotNow):  # 300 minutes: doesn't fit with Up in
        night.toggle_preselect(room, room.movies.get(title="Long"))
    night.start(room)
    assert night.current_pick(room).movie.title != "Up"
    assert [m.title for m in night.lineup(room)] == ["Up"]
    with pytest.raises(night.NotNow):
        night.toggle_preselect(room, up)


@pytest.mark.django_db
def test_reset_keeping_the_lineup_keeps_its_order(room):
    night.start(room)
    for title in ("Shrek 2", "Up"):
        night.add_to_lineup(room, room.movies.get(title=title))
    night.reorder_lineup(room, [room.movies.get(title=t).pk for t in ("Up", "Shrek 2")])
    night.end_night(room)
    night.new_night(room, keep_lineup=True)
    room.refresh_from_db()
    assert room.phase == Room.LOBBY and [m.title for m in night.lineup(room)] == ["Up", "Shrek 2"]
    assert not Pick.objects.filter(room=room).exclude(status=Pick.PASSED).exists()


@pytest.mark.django_db
def test_the_first_draw_cycles_until_released(room, monkeypatch):
    monkeypatch.setattr("rooms.night.HOLD_FIRST_DRAW", True)
    room.settings = {**room.settings, "cycle_animation": True}
    room.save()
    pick = night.start(room)
    assert pick.held and pick.reveal_at - pick.created_at > timedelta(hours=1)
    assert not night.resolve_due(pick, pick.created_at + timedelta(minutes=10))  # nothing closes meanwhile
    pick = night.release(pick)
    assert not pick.held
    assert abs((pick.reveal_at - timezone.now()).total_seconds() - night.CYCLE_SECONDS) < 0.5
    with pytest.raises(night.NotNow):
        night.release(pick)
    night.override(pick, "accept")
    assert not night.draw_next(room).held  # later draws don't wait


@pytest.mark.django_db
def test_movies_under_the_minimum_ratings_are_not_ranked(room):
    from rooms.models import Rater, Rating
    from rooms.services import ranked_movies
    # Long has the best scores; take one of its two ratings away and ask for two
    Rating.objects.filter(movie__title="Long", rater__name="Bob").delete()
    room.settings = {**room.settings, "min_votes": 2}
    room.save()
    movies = {m.title: m for m in ranked_movies(room)}
    assert movies["Long"].rank is None and movies["Long"].score is None and movies["Long"].raw_score == 10
    assert movies["Coco"].rank == 1
    room.settings = {**room.settings, "min_votes": 0}
    room.save()
    assert {m.title: m for m in ranked_movies(room)}["Long"].rank == 1
