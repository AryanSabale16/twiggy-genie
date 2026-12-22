from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import get_db
from ..models import User
from ..services import cart, menu, orders, search, tracking

router = APIRouter(prefix="/api", tags=["commerce"])


class AddItem(BaseModel):
    dish_id: str
    quantity: int = 1


class SetQuantity(BaseModel):
    quantity: int = Field(ge=0)


class PlaceOrder(BaseModel):
    confirmation_id: str
    acknowledge_high_value: bool = False


@router.get("/restaurants")
def list_restaurants(
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = Query(None, gt=0),
    min_rating: float | None = Query(None, ge=0, le=5),
    max_eta: int | None = Query(None, gt=0),
    limit: int = Query(10, ge=1, le=20),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return search.search_restaurants(
        db, user, cuisine=cuisine, veg_only=veg_only, max_price=max_price,
        min_rating=min_rating, max_eta=max_eta, limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    return menu.get_menu(db, user, restaurant_id)


@router.get("/cart")
def get_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.view_cart(db, user)


@router.post("/cart/items")
def add_item(body: AddItem, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    return cart.add_to_cart(db, user, body.dish_id, body.quantity)


@router.patch("/cart/items/{dish_id}")
def change_item(dish_id: str, body: SetQuantity, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    return cart.set_quantity(db, user, dish_id, body.quantity)


@router.delete("/cart")
def empty_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.clear_cart(db, user)


@router.post("/orders/preview")
def preview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.preview_order(db, user)


@router.post("/orders")
def place(body: PlaceOrder, user: User = Depends(current_user),
          db: Session = Depends(get_db)):
    return orders.place_order(db, user, body.confirmation_id, body.acknowledge_high_value)


@router.get("/orders/latest")
def latest_order(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return tracking.track_order(db, user)


@router.get("/orders/{order_id}")
def get_order(order_id: int, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    return tracking.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    return tracking.cancel_order(db, user, order_id)