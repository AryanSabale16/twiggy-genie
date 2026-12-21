from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Dish, Restaurant, User
from app.services.cart import add_to_cart, clear_cart, set_quantity, view_cart
from app.services.errors import ServiceError
from app.services.hours import IST

NOON = datetime(2026, 12, 22, 13, 0, tzinfo=IST)


def make_restaurant(id, city="Pune", is_open=True):
    return Restaurant(
        id=id, name=f"Place {id}", city=city, cuisine="Chinese", description="x",
        lat=18.5, lng=73.8, rating=4.5, open_hours="10:00-23:00",
        is_open=is_open, price_band=2,
    )


def make_dish(id, restaurant_id, veg_type="veg", allergens=(), price=200):
    return Dish(
        id=id, restaurant_id=restaurant_id, name=f"Dish {id}", veg_type=veg_type,
        jain_friendly=False, spice_level=2, allergens=list(allergens),
        price=price, prep_minutes=15, rating=4.0,
    )


def make_user(id=1):
    return User(
        id=id, email=None, password_hash=None, diet="veg", allergens=["peanut"],
        city="Pune", address="", budget=500,
    )


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            make_restaurant("R1"),
            make_restaurant("R2"),
            make_restaurant("R3", is_open=False),
            make_restaurant("R4", city="Mumbai"),
            make_dish("D1", "R1"),
            make_dish("D2", "R1", veg_type="nonveg"),
            make_dish("D3", "R1", allergens=["peanut"]),
            make_dish("D4", "R2", price=150),
            make_dish("D5", "R3"),
            make_dish("D6", "R4"),
            make_user(1),
        ])
        session.commit()
        yield session


@pytest.fixture
def user(db):
    return db.get(User, 1)


def add(db, user, dish_id, quantity=1):
    return add_to_cart(db, user, dish_id, quantity, now=NOON)


def code_of(func, *args):
    with pytest.raises(ServiceError) as err:
        func(*args)
    return err.value.code


def test_add_and_view(db, user):
    add(db, user, "D1", 2)
    cart = view_cart(db, user)
    assert cart["restaurant"]["id"] == "R1"
    assert cart["items"][0]["quantity"] == 2
    assert cart["total"] == 400


def test_adding_same_dish_increases_quantity(db, user):
    add(db, user, "D1", 1)
    add(db, user, "D1", 2)
    assert view_cart(db, user)["items"][0]["quantity"] == 3


def test_allergen_is_blocked_and_cart_stays_empty(db, user):
    assert code_of(add, db, user, "D3") == "ALLERGEN_CONFLICT"
    assert view_cart(db, user)["item_count"] == 0


def test_diet_is_blocked(db, user):
    assert code_of(add, db, user, "D2") == "DIET_CONFLICT"


def test_closed_restaurant_is_blocked(db, user):
    assert code_of(add, db, user, "D5") == "RESTAURANT_CLOSED"


def test_other_city_is_blocked(db, user):
    assert code_of(add, db, user, "D6") == "NOT_DELIVERABLE"


def test_cart_holds_one_restaurant_only(db, user):
    add(db, user, "D1")
    assert code_of(add, db, user, "D4") == "DIFFERENT_RESTAURANT"


def test_quantity_limits(db, user):
    assert code_of(add, db, user, "D1", 0) == "INVALID_QUANTITY"
    assert code_of(add, db, user, "D1", 51) == "INVALID_QUANTITY"
    add(db, user, "D1", 50)
    assert code_of(add, db, user, "D1", 1) == "INVALID_QUANTITY"


def test_unknown_dish(db, user):
    assert code_of(add, db, user, "D9999") == "DISH_NOT_FOUND"


def test_set_quantity_and_remove(db, user):
    add(db, user, "D1")
    set_quantity(db, user, "D1", 3)
    assert view_cart(db, user)["items"][0]["quantity"] == 3
    set_quantity(db, user, "D1", 0)
    assert view_cart(db, user)["item_count"] == 0


def test_clear_cart(db, user):
    add(db, user, "D1", 2)
    assert clear_cart(db, user)["items"] == []


def test_carts_are_private_per_user(db, user):
    add(db, user, "D1")
    other = make_user(2)
    db.add(other)
    db.commit()
    assert view_cart(db, other)["item_count"] == 0