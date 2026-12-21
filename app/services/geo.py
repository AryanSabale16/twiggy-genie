import math

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Restaurant

EARTH_RADIUS_KM = 6371
SPEED_KMH = 20


def haversine_km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    travel = math.ceil(distance_km / SPEED_KMH * 60)
    return prep_minutes + travel


def city_center(db: Session, city: str) -> tuple[float, float] | None:
    row = db.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
        .where(Restaurant.city == city)
    ).one()
    if row[0] is None:
        return None
    return row[0], row[1]