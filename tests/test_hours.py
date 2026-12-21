from datetime import datetime
from types import SimpleNamespace

from app.services.hours import IST, restaurant_open


def rest(hours="10:00-23:00", is_open=True):
    return SimpleNamespace(open_hours=hours, is_open=is_open)


def at(hour, minute=0):
    return datetime(2026, 12, 22, hour, minute, tzinfo=IST)


def test_closed_flag_always_wins():
    assert not restaurant_open(rest(is_open=False), at(12), enforce_hours=True)
    assert not restaurant_open(rest(is_open=False), at(12), enforce_hours=False)


def test_normal_hours():
    assert restaurant_open(rest(), at(10, 0), enforce_hours=True)
    assert restaurant_open(rest(), at(22, 59), enforce_hours=True)
    assert not restaurant_open(rest(), at(23, 0), enforce_hours=True)
    assert not restaurant_open(rest(), at(9, 59), enforce_hours=True)


def test_overnight_hours():
    night = rest("18:00-02:00")
    assert restaurant_open(night, at(23), enforce_hours=True)
    assert restaurant_open(night, at(1), enforce_hours=True)
    assert not restaurant_open(night, at(2), enforce_hours=True)
    assert not restaurant_open(night, at(12), enforce_hours=True)


def test_hours_can_be_switched_off():
    assert restaurant_open(rest(), at(3), enforce_hours=False)