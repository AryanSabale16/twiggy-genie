from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CartItem, Dish, Restaurant
from .errors import ServiceError
from .guardrails import allergen_conflicts, diet_allows
from .hours import restaurant_open

MAX_QTY = 50


def _check_quantity(quantity: int) -> None:
    if not 1 <= quantity <= MAX_QTY:
        raise ServiceError("INVALID_QUANTITY", f"Quantity must be between 1 and {MAX_QTY}.")


def add_to_cart(db: Session, user, dish_id: str, quantity: int = 1, now=None) -> dict:
    _check_quantity(quantity)

    dish = db.get(Dish, dish_id)
    if dish is None:
        raise ServiceError("DISH_NOT_FOUND", f"No dish {dish_id}.")
    restaurant = db.get(Restaurant, dish.restaurant_id)

    if restaurant.city != user.city:
        raise ServiceError("NOT_DELIVERABLE", "This restaurant does not deliver to your city.")
    if not restaurant_open(restaurant, now):
        raise ServiceError("RESTAURANT_CLOSED", f"{restaurant.name} is closed right now.")
    if not diet_allows(user.diet, dish):
        raise ServiceError("DIET_CONFLICT", f"{dish.name} does not fit your {user.diet} diet.")
    conflicts = allergen_conflicts(user.allergens, dish)
    if conflicts:
        raise ServiceError(
            "ALLERGEN_CONFLICT", f"{dish.name} contains {', '.join(conflicts)}."
        )

    items = db.scalars(select(CartItem).where(CartItem.user_id == user.id)).all()
    if items:
        other = db.get(Dish, items[0].dish_id)
        if other.restaurant_id != dish.restaurant_id:
            other_restaurant = db.get(Restaurant, other.restaurant_id)
            raise ServiceError(
                "DIFFERENT_RESTAURANT",
                f"Your cart has items from {other_restaurant.name}. Clear the cart first.",
            )

    existing = db.get(CartItem, (user.id, dish_id))
    if existing:
        _check_quantity(existing.quantity + quantity)
        existing.quantity += quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    db.commit()
    return view_cart(db, user)


def set_quantity(db: Session, user, dish_id: str, quantity: int) -> dict:
    item = db.get(CartItem, (user.id, dish_id))
    if item is None:
        raise ServiceError("ITEM_NOT_IN_CART", "That dish is not in your cart.")
    if quantity == 0:
        db.delete(item)
    else:
        _check_quantity(quantity)
        item.quantity = quantity
    db.commit()
    return view_cart(db, user)


def clear_cart(db: Session, user) -> dict:
    for item in db.scalars(select(CartItem).where(CartItem.user_id == user.id)):
        db.delete(item)
    db.commit()
    return view_cart(db, user)


def view_cart(db: Session, user) -> dict:
    rows = db.execute(
        select(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .where(CartItem.user_id == user.id)
        .order_by(Dish.id)
    ).all()
    if not rows:
        return {"restaurant": None, "items": [], "item_count": 0, "total": 0}

    restaurant = db.get(Restaurant, rows[0][1].restaurant_id)
    items = [
        {
            "dish_id": dish.id,
            "name": dish.name,
            "price": dish.price,
            "quantity": item.quantity,
            "line_total": dish.price * item.quantity,
        }
        for item, dish in rows
    ]
    return {
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "items": items,
        "item_count": sum(i["quantity"] for i in items),
        "total": sum(i["line_total"] for i in items),
    }