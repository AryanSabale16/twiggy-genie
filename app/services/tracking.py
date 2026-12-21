import math
import os
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Order, OrderItem, Restaurant
from .errors import ServiceError
from .hours import IST

CANCELLABLE = {"PLACED", "ACCEPTED", "PREPARING"}


def _speed() -> float:
    return float(os.getenv("SIM_SPEED", "10"))


def _timestamp(now) -> int:
    return int((now or datetime.now(IST)).timestamp())


def _delivered_at(order) -> int:
    return max(order.eta_minutes, order.prep_minutes + 1)


def _elapsed(order, now_ts: int, speed: float) -> float:
    return (now_ts - order.placed_at) / 60 * speed


def order_status(order, now_ts: int, speed: float) -> str:
    if order.cancelled_at is not None:
        return "CANCELLED"
    elapsed = _elapsed(order, now_ts, speed)
    if elapsed >= _delivered_at(order):
        return "DELIVERED"
    if elapsed >= order.prep_minutes:
        return "OUT_FOR_DELIVERY"
    if elapsed >= 2:
        return "PREPARING"
    if elapsed >= 1:
        return "ACCEPTED"
    return "PLACED"


def _get_order(db: Session, user, order_id) -> Order:
    if order_id is None:
        order = db.scalars(
            select(Order).where(Order.user_id == user.id).order_by(Order.id.desc())
        ).first()
    else:
        order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ServiceError("ORDER_NOT_FOUND", "No such order.")
    return order


def _describe(db: Session, order: Order, now_ts: int, speed: float) -> dict:
    status = order_status(order, now_ts, speed)
    restaurant = db.get(Restaurant, order.restaurant_id)
    items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
    ).all()
    remaining = None
    if status not in ("CANCELLED", "DELIVERED"):
        remaining = max(0, math.ceil(_delivered_at(order) - _elapsed(order, now_ts, speed)))
    return {
        "order_id": order.id,
        "status": status,
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "items": [{"name": i.name, "price": i.price, "quantity": i.quantity} for i in items],
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "minutes_remaining": remaining,
    }


def track_order(db: Session, user, order_id=None, now=None, speed=None) -> dict:
    order = _get_order(db, user, order_id)
    speed = _speed() if speed is None else speed
    return _describe(db, order, _timestamp(now), speed)


def cancel_order(db: Session, user, order_id, now=None, speed=None) -> dict:
    order = _get_order(db, user, order_id)
    speed = _speed() if speed is None else speed
    now_ts = _timestamp(now)

    status = order_status(order, now_ts, speed)
    if status == "CANCELLED":
        raise ServiceError("ALREADY_CANCELLED", "This order is already cancelled.")
    if status not in CANCELLABLE:
        raise ServiceError("CANNOT_CANCEL", f"The order is {status} and can no longer be cancelled.")

    order.cancelled_at = now_ts
    db.commit()
    return _describe(db, order, now_ts, speed)