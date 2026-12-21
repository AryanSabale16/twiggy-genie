from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import CartItem, Dish, Order, Restaurant, User
from app.services.cart import add_to_cart
from app.services.errors import ServiceError
from app.services.hours import IST
from app.services.orders import place_order, preview_order

NOON = datetime(2026, 12, 22, 13, 0, tzinfo=IST)


def make_user(id):
    return User(id=id, email=None, password_hash=None, diet="veg", allergens=[],
                city="Pune", address="12 MG Road", budget=500)


def make_dish(id, price, allergens=()):
    return Dish(id=id, restaurant_id="R1", name=f"Dish {id}", veg_type="veg",
                jain_friendly=False, spice_level=2, allergens=list(allergens),
                price=price, prep_minutes=15, rating=4.0)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Restaurant(id="R1", name="Place R1", city="Pune", cuisine="Chinese",
                       description="x", lat=18.5, lng=73.8, rating=4.5,
                       open_hours="10:00-23:00", is_open=True, price_band=2),
            make_dish("D1", 200, ["dairy"]),
            make_dish("D2", 1500),
            make_user(1),
            make_user(2),
        ])
        session.commit()
        yield session


@pytest.fixture
def user(db):
    return db.get(User, 1)


def code_of(func, *args, **kwargs):
    with pytest.raises(ServiceError) as err:
        func(*args, **kwargs)
    return err.value.code


def fill(db, user, dish_id="D1", quantity=1):
    add_to_cart(db, user, dish_id, quantity, now=NOON)


def test_preview_returns_id_and_summary(db, user):
    fill(db, user)
    preview = preview_order(db, user, now=NOON)
    assert preview["confirmation_id"]
    assert preview["total"] == 200
    assert preview["eta_minutes"] == 15
    assert preview["requires_high_value_ack"] is False


def test_preview_of_empty_cart_fails(db, user):
    assert code_of(preview_order, db, user, now=NOON) == "EMPTY_CART"


def test_place_rejects_unknown_id(db, user):
    fill(db, user)
    assert code_of(place_order, db, user, "made-up-id", now=NOON) == "INVALID_CONFIRMATION"


def test_place_success_creates_order_and_clears_cart(db, user):
    fill(db, user, quantity=2)
    preview = preview_order(db, user, now=NOON)
    result = place_order(db, user, preview["confirmation_id"], now=NOON)
    assert result["status"] == "PLACED"
    order = db.scalars(select(Order)).one()
    assert order.total == 400
    assert db.scalars(select(CartItem)).all() == []


def test_confirmation_is_single_use(db, user):
    fill(db, user)
    cid = preview_order(db, user, now=NOON)["confirmation_id"]
    place_order(db, user, cid, now=NOON)
    fill(db, user)
    assert code_of(place_order, db, user, cid, now=NOON) == "CONFIRMATION_USED"


def test_confirmation_expires(db, user):
    fill(db, user)
    cid = preview_order(db, user, now=NOON)["confirmation_id"]
    later = NOON + timedelta(seconds=301)
    assert code_of(place_order, db, user, cid, now=later) == "CONFIRMATION_EXPIRED"


def test_cart_change_invalidates_confirmation(db, user):
    fill(db, user)
    cid = preview_order(db, user, now=NOON)["confirmation_id"]
    fill(db, user)
    assert code_of(place_order, db, user, cid, now=NOON) == "CART_CHANGED"


def test_other_users_id_is_rejected(db, user):
    fill(db, user)
    cid = preview_order(db, user, now=NOON)["confirmation_id"]
    other = db.get(User, 2)
    assert code_of(place_order, db, other, cid, now=NOON) == "INVALID_CONFIRMATION"


def test_new_preview_replaces_old_one(db, user):
    fill(db, user)
    first = preview_order(db, user, now=NOON)["confirmation_id"]
    second = preview_order(db, user, now=NOON)["confirmation_id"]
    assert code_of(place_order, db, user, first, now=NOON) == "CONFIRMATION_USED"
    assert place_order(db, user, second, now=NOON)["status"] == "PLACED"


def test_high_value_order_needs_second_confirmation(db, user):
    fill(db, user, "D2", 2)
    preview = preview_order(db, user, now=NOON)
    assert preview["requires_high_value_ack"] is True
    cid = preview["confirmation_id"]
    assert code_of(place_order, db, user, cid, now=NOON) == "HIGH_VALUE_NOT_ACKNOWLEDGED"
    result = place_order(db, user, cid, acknowledge_high_value=True, now=NOON)
    assert result["total"] == 3000


def test_profile_change_is_rechecked_at_place_time(db, user):
    fill(db, user)
    cid = preview_order(db, user, now=NOON)["confirmation_id"]
    user.allergens = ["dairy"]
    db.commit()
    assert code_of(place_order, db, user, cid, now=NOON) == "ALLERGEN_CONFLICT"


def test_restaurant_closing_is_rechecked_at_place_time(db, user):
    fill(db, user)
    cid = preview_order(db, user, now=NOON)["confirmation_id"]
    db.get(Restaurant, "R1").is_open = False
    db.commit()
    assert code_of(place_order, db, user, cid, now=NOON) == "RESTAURANT_CLOSED"