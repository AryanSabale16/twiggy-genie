ALLOWED_VEG_TYPES = {
    "veg": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


def diet_allows(diet, dish) -> bool:
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    allowed = ALLOWED_VEG_TYPES.get(diet)
    if allowed is None:
        return False
    return dish.veg_type in allowed


def allergen_conflicts(user_allergens, dish) -> list[str]:
    wanted = {a.lower() for a in user_allergens}
    return sorted(wanted & {a.lower() for a in dish.allergens})