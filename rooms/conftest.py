import pytest


@pytest.fixture(autouse=True)
def no_first_draw_hold(monkeypatch):
    """The night's first draw waits for the host's space bar; the timing tests count from the
    start. test_the_first_draw_cycles_until_released checks the hold."""
    monkeypatch.setattr("rooms.night.HOLD_FIRST_DRAW", False)
