from types import SimpleNamespace

from app.services.guardrails import allergen_conflicts, diet_allows


def dish(veg_type="veg", jain=False, allergens=()):
    return SimpleNamespace(veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


def test_veg_blocks_egg_and_nonveg():
    assert diet_allows("veg", dish("veg"))
    assert not diet_allows("veg", dish("egg"))
    assert not diet_allows("veg", dish("nonveg"))


def test_eggetarian_allows_egg_but_not_nonveg():
    assert diet_allows("eggetarian", dish("egg"))
    assert not diet_allows("eggetarian", dish("nonveg"))


def test_nonveg_allows_everything():
    for kind in ("veg", "egg", "nonveg"):
        assert diet_allows("nonveg", dish(kind))


def test_jain_needs_veg_and_jain_friendly():
    assert diet_allows("jain", dish("veg", jain=True))
    assert not diet_allows("jain", dish("veg", jain=False))
    assert not diet_allows("jain", dish("egg", jain=True))


def test_unknown_diet_or_veg_type_fails_closed():
    assert not diet_allows("vegan", dish("veg"))
    assert not diet_allows("veg", dish("fish"))


def test_allergen_conflict_found():
    assert allergen_conflicts(["peanut"], dish(allergens=["dairy", "peanut"])) == ["peanut"]


def test_no_conflict_and_no_allergens():
    assert allergen_conflicts(["peanut"], dish(allergens=["dairy"])) == []
    assert allergen_conflicts([], dish(allergens=["peanut"])) == []


def test_allergen_match_ignores_case():
    assert allergen_conflicts(["Peanut"], dish(allergens=["peanut"])) == ["peanut"]