import hashlib
import secrets
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..models import CartItem, Confirmation, Dish, Order, OrderItem, Restaurant
from .errors import ServiceError
from .geo import city_center, eta_minutes, haversine_km
from .guardrails import allergen_conflicts, diet_allows
from .hours import IST, restaurant_open

CONFIRMATION_TTL = 300
HIGH_VALUE = 2000


def _timestamp(now) -> int:
    return int((now or datetime.now(IST)).timestamp())


def _load_cart(db: Session, user):
    return db.execute(
        select(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .where(CartItem.user_id == user.id)
        .order_by(Dish.id)
    ).all()


def _cart_hash(user, rows) -> str:
    parts = [str(user.id)]
    parts += [f"{dish.id}:{item.quantity}:{dish.price}" for item, dish in rows]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _validate(db: Session, user, rows, now) -> Restaurant:
    if not rows:
        raise ServiceError("EMPTY_CART", "Your cart is empty.")
    restaurant = db.get(Restaurant, rows[0][1].restaurant_id)
    if restaurant.city != user.city:
        raise ServiceError("NOT_DELIVERABLE", "This restaurant does not deliver to your city.")
    if not restaurant_open(restaurant, now):
        raise ServiceError("RESTAURANT_CLOSED", f"{restaurant.name} is closed right now.")
    for _, dish in rows:
        if not diet_allows(user.diet, dish):
            raise ServiceError("DIET_CONFLICT", f"{dish.name} does not fit your {user.diet} diet.")
        conflicts = allergen_conflicts(user.allergens, dish)
        if conflicts:
            raise ServiceError("ALLERGEN_CONFLICT", f"{dish.name} contains {', '.join(conflicts)}.")
    return restaurant


def _eta(db: Session, user, restaurant, rows) -> tuple[int, int]:
    center = city_center(db, user.city)
    distance = haversine_km(center[0], center[1], restaurant.lat, restaurant.lng)
    prep = max(dish.prep_minutes for _, dish in rows)
    return prep, eta_minutes(prep, distance)


def preview_order(db: Session, user, now=None) -> dict:
    rows = _load_cart(db, user)
    restaurant = _validate(db, user, rows, now)
    _, eta = _eta(db, user, restaurant, rows)
    total = sum(dish.price * item.quantity for item, dish in rows)

    # A new preview cancels any older one, so only one id is live at a time.
    db.execute(
        update(Confirmation)
        .where(Confirmation.user_id == user.id, Confirmation.used == False)  # noqa: E712
        .values(used=True)
    )
    confirmation = Confirmation(
        id=secrets.token_urlsafe(16),
        user_id=user.id,
        cart_hash=_cart_hash(user, rows),
        total=total,
        high_value=total > HIGH_VALUE,
        expires_at=_timestamp(now) + CONFIRMATION_TTL,
        used=False,
    )
    db.add(confirmation)
    db.commit()

    return {
        "confirmation_id": confirmation.id,
        "expires_in_seconds": CONFIRMATION_TTL,
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "items": [
            {"name": dish.name, "price": dish.price, "quantity": item.quantity,
             "line_total": dish.price * item.quantity}
            for item, dish in rows
        ],
        "total": total,
        "eta_minutes": eta,
        "deliver_to": {"city": user.city, "address": user.address},
        "over_budget": total > user.budget,
        "requires_high_value_ack": total > HIGH_VALUE,
    }


def place_order(db: Session, user, confirmation_id: str,
                acknowledge_high_value: bool = False, now=None) -> dict:
    confirmation = db.get(Confirmation, confirmation_id)
    # Unknown ids and other people's ids get the same answer on purpose.
    if confirmation is None or confirmation.user_id != user.id:
        raise ServiceError("INVALID_CONFIRMATION", "Invalid confirmation id. Call preview_order first.")
    if confirmation.used:
        raise ServiceError("CONFIRMATION_USED", "This confirmation was already used or replaced.")
    if confirmation.expires_at < _timestamp(now):
        raise ServiceError("CONFIRMATION_EXPIRED", "This confirmation expired. Preview the order again.")

    rows = _load_cart(db, user)
    restaurant = _validate(db, user, rows, now)
    if _cart_hash(user, rows) != confirmation.cart_hash:
        raise ServiceError("CART_CHANGED", "Your cart changed after the preview. Preview it again.")
    if confirmation.high_value and not acknowledge_high_value:
        raise ServiceError(
            "HIGH_VALUE_NOT_ACKNOWLEDGED",
            f"Orders above Rs {HIGH_VALUE} need a second explicit confirmation.",
        )

    # Mark it used only if it is still unused, so two simultaneous calls cannot both win.
    claimed = db.execute(
        update(Confirmation)
        .where(Confirmation.id == confirmation_id, Confirmation.used == False)  # noqa: E712
        .values(used=True)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise ServiceError("CONFIRMATION_USED", "This confirmation was already used or replaced.")

    prep, eta = _eta(db, user, restaurant, rows)
    order = Order(
        user_id=user.id, restaurant_id=restaurant.id, total=confirmation.total,
        eta_minutes=eta, prep_minutes=prep, placed_at=_timestamp(now),
    )
    db.add(order)
    db.flush()
    for item, dish in rows:
        db.add(OrderItem(order_id=order.id, dish_id=dish.id, name=dish.name,
                         price=dish.price, quantity=item.quantity))
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()

    return {
        "order_id": order.id,
        "status": "PLACED",
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "total": order.total,
        "eta_minutes": eta,
    }