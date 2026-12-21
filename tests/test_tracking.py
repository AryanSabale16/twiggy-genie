from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Order, OrderItem, Restaurant, User
from app.services.errors import ServiceError
from app.services.hours import IST
from app.services.tracking import cancel_order, order_status, track_order

NOON = datetime(2026, 12, 22, 13, 0, tzinfo=IST)
T0 = int(NOON.timestamp())


def fake_order(prep=15, eta=30, cancelled_at=None):
    return SimpleNamespace(placed_at=0, prep_minutes=prep, eta_minutes=eta, cancelled_at=cancelled_at)


@pytest.mark.parametrize("seconds, expected", [
    (0, "PLACED"),
    (59, "PLACED"),
    (60, "ACCEPTED"),
    (119, "ACCEPTED"),
    (120, "PREPARING"),
    (899, "PREPARING"),
    (900, "OUT_FOR_DELIVERY"),
    (1799, "OUT_FOR_DELIVERY"),
    (1800, "DELIVERED"),
])
def test_status_timeline_in_real_time(seconds, expected):
    assert order_status(fake_order(), seconds, speed=1) == expected


def test_cancelled_overrides_everything():
    assert order_status(fake_order(cancelled_at=5), 5000, speed=1) == "CANCELLED"


def test_speed_scales_time():
    assert order_status(fake_order(), 90, speed=10) == "OUT_FOR_DELIVERY"


def test_zero_travel_still_has_a_delivery_stage():
    order = fake_order(prep=15, eta=15)
    assert order_status(order, 15 * 60, speed=1) == "OUT_FOR_DELIVERY"
    assert order_status(order, 16 * 60, speed=1) == "DELIVERED"


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            User(id=1, email=None, password_hash=None, diet="veg", allergens=[],
                 city="Pune", address="", budget=500),
            User(id=2, email=None, password_hash=None, diet="veg", allergens=[],
                 city="Pune", address="", budget=500),
            Restaurant(id="R1", name="Place R1", city="Pune", cuisine="Chinese",
                       description="x", lat=18.5, lng=73.8, rating=4.5,
                       open_hours="10:00-23:00", is_open=True, price_band=2),
            Order(id=1, user_id=1, restaurant_id="R1", total=200, eta_minutes=30,
                  prep_minutes=15, placed_at=T0),
            OrderItem(order_id=1, dish_id="D1", name="Dish D1", price=200, quantity=1),
        ])
        session.commit()
        yield session


@pytest.fixture
def user(db):
    return db.get(User, 1)


def later(minutes):
    return NOON + timedelta(minutes=minutes)


def code_of(func, *args, **kwargs):
    with pytest.raises(ServiceError) as err:
        func(*args, **kwargs)
    return err.value.code


def test_track_returns_details(db, user):
    result = track_order(db, user, 1, now=later(5), speed=1)
    assert result["status"] == "PREPARING"
    assert result["items"][0]["name"] == "Dish D1"
    assert result["total"] == 200
    assert result["minutes_remaining"] == 25


def test_track_without_id_returns_latest(db, user):
    assert track_order(db, user, now=later(0), speed=1)["order_id"] == 1


def test_track_hides_other_users_orders(db):
    other = db.get(User, 2)
    assert code_of(track_order, db, other, 1, now=later(5), speed=1) == "ORDER_NOT_FOUND"
    assert code_of(track_order, db, other, now=later(5), speed=1) == "ORDER_NOT_FOUND"


def test_cancel_while_preparing(db, user):
    result = cancel_order(db, user, 1, now=later(5), speed=1)
    assert result["status"] == "CANCELLED"
    assert track_order(db, user, 1, now=later(40), speed=1)["status"] == "CANCELLED"


def test_cancel_after_dispatch_is_refused(db, user):
    assert code_of(cancel_order, db, user, 1, now=later(20), speed=1) == "CANNOT_CANCEL"


def test_cancel_delivered_is_refused(db, user):
    assert code_of(cancel_order, db, user, 1, now=later(45), speed=1) == "CANNOT_CANCEL"


def test_cancel_twice(db, user):
    cancel_order(db, user, 1, now=later(1), speed=1)
    assert code_of(cancel_order, db, user, 1, now=later(2), speed=1) == "ALREADY_CANCELLED"


def test_cannot_cancel_other_users_order(db):
    other = db.get(User, 2)
    assert code_of(cancel_order, db, other, 1, now=later(1), speed=1) == "ORDER_NOT_FOUND"