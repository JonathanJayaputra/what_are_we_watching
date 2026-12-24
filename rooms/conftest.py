import pytest


@pytest.fixture(autouse=True)
def no_start_lead(monkeypatch):
    """The first draw's lead (the main screen's 3, 2, 1) is a screen effect; the timing tests
    count from the start. test_the_first_draw_waits_for_the_countdown checks it."""
    monkeypatch.setattr("rooms.night.START_LEAD_SECONDS", 0)
