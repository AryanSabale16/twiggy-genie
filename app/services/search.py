from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Dish, Restaurant
from .geo import city_center, eta_minutes, haversine_km
from .guardrails import allergen_conflicts, diet_allows
from .hours import restaurant_open


def search_restaurants(
    db: Session,
    user,
    *,
    cuisine=None,
    veg_only=False,
    max_price=None,
    min_rating=None,
    max_eta=None,
    now=None,
    limit=10,
) -> list[dict]:
    center = city_center(db, user.city)
    if center is None:
        return []

    query = select(Restaurant).where(Restaurant.city == user.city)
    if cuisine:
        query = query.where(func.lower(Restaurant.cuisine) == cuisine.lower())
    if min_rating is not None:
        query = query.where(Restaurant.rating >= min_rating)
    restaurants = [r for r in db.scalars(query) if restaurant_open(r, now)]
    if not restaurants:
        return []

    ids = [r.id for r in restaurants]
    dishes_by_restaurant = {}
    for dish in db.scalars(select(Dish).where(Dish.restaurant_id.in_(ids))):
        dishes_by_restaurant.setdefault(dish.restaurant_id, []).append(dish)

    results = []
    for r in restaurants:
        distance = haversine_km(center[0], center[1], r.lat, r.lng)
        etas = []
        for dish in dishes_by_restaurant.get(r.id, []):
            if not diet_allows(user.diet, dish):
                continue
            if allergen_conflicts(user.allergens, dish):
                continue
            if veg_only and dish.veg_type != "veg":
                continue
            if max_price is not None and dish.price > max_price:
                continue
            eta = eta_minutes(dish.prep_minutes, distance)
            if max_eta is not None and eta > max_eta:
                continue
            etas.append(eta)
        if not etas:
            continue
        results.append({
            "id": r.id,
            "name": r.name,
            "cuisine": r.cuisine,
            "rating": r.rating,
            "price_band": r.price_band,
            "distance_km": round(distance, 1),
            "eta_minutes": min(etas),
            "matching_dishes": len(etas),
        })

    results.sort(key=lambda x: (-x["rating"], x["eta_minutes"]))
    return results[:limit]