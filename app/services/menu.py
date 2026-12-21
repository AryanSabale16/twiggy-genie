from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Dish, Restaurant
from .errors import ServiceError
from .guardrails import allergen_conflicts, diet_allows
from .hours import restaurant_open


def get_menu(db: Session, user, restaurant_id: str, now=None) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise ServiceError("RESTAURANT_NOT_FOUND", f"No restaurant {restaurant_id}.")
    if restaurant.city != user.city:
        raise ServiceError("NOT_DELIVERABLE", "This restaurant does not deliver to your city.")

    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
    ).all()
    visible = [
        d for d in dishes
        if diet_allows(user.diet, d) and not allergen_conflicts(user.allergens, d)
    ]
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "cuisine": restaurant.cuisine,
        "rating": restaurant.rating,
        "open": restaurant_open(restaurant, now),
        "hidden_count": len(dishes) - len(visible),
        "dishes": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
            }
            for d in visible
        ],
    }