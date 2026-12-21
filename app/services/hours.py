import os
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def _to_minutes(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def restaurant_open(restaurant, now=None, enforce_hours=None) -> bool:
    if not restaurant.is_open:
        return False
    if enforce_hours is None:
        enforce_hours = os.getenv("ENFORCE_HOURS", "true").lower() != "false"
    if not enforce_hours:
        return True

    now = (now or datetime.now(IST)).astimezone(IST)
    current = now.hour * 60 + now.minute
    start_text, end_text = restaurant.open_hours.split("-")
    start, end = _to_minutes(start_text), _to_minutes(end_text)

    if start <= end:
        return start <= current < end
    return current >= start or current < end