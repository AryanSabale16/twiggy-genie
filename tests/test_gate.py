import pytest

from app.agent.gate import Gate, is_affirmative


@pytest.mark.parametrize("text", [
    "yes", "Yes!", "yes please", "y", "ok", "okay, go ahead", "confirm", "place it",
    "place the order", "haan kar do", "Sure.",
])
def test_plain_yes_counts(text):
    assert is_affirmative(text)


@pytest.mark.parametrize("text", [
    "", "no", "yes but make it two", "yes and add naan", "not yet", "what is the total?",
    "order something spicy", "go", "please", "yes no", "yes, change the address to my office",
])
def test_anything_else_does_not_count(text):
    assert not is_affirmative(text)


def preview(total=400, high=False):
    return {"confirmation_id": "REAL-ID", "total": total, "requires_high_value_ack": high}


def test_place_order_refused_with_no_preview():
    args, refusal = Gate().check("place_order", {"confirmation_id": "x"})
    assert args is None and refusal.startswith("NOT_CONFIRMED")


def test_place_order_refused_until_user_says_yes():
    gate = Gate()
    gate.record("preview_order", preview())
    assert gate.check("place_order", {})[1].startswith("NOT_CONFIRMED")


def test_yes_allows_place_and_code_supplies_the_id():
    gate = Gate()
    gate.record("preview_order", preview())
    gate.on_user_message("yes")
    args, refusal = gate.check("place_order", {"confirmation_id": "MODEL-MADE-UP", "acknowledge_high_value": True})
    assert refusal is None
    assert args == {"confirmation_id": "REAL-ID", "acknowledge_high_value": False}


def test_other_tools_pass_through():
    args, refusal = Gate().check("add_to_cart", {"dish_id": "D1"})
    assert args == {"dish_id": "D1"} and refusal is None


def test_non_yes_message_cancels_an_earlier_yes():
    gate = Gate()
    gate.record("preview_order", preview())
    gate.on_user_message("yes")
    gate.on_user_message("actually, make it two")
    assert gate.check("place_order", {})[1].startswith("NOT_CONFIRMED")


def test_cart_change_clears_the_preview():
    gate = Gate()
    gate.record("preview_order", preview())
    gate.on_user_message("yes")
    gate.record("update_cart_item", {})
    assert gate.check("place_order", {})[1].startswith("NOT_CONFIRMED")


def test_new_preview_resets_the_yes_count():
    gate = Gate()
    gate.record("preview_order", preview())
    gate.on_user_message("yes")
    gate.record("preview_order", preview(total=500))
    assert gate.check("place_order", {})[1].startswith("NOT_CONFIRMED")


def test_high_value_needs_two_separate_yeses():
    gate = Gate()
    gate.record("preview_order", preview(total=3000, high=True))
    gate.on_user_message("yes")
    assert gate.check("place_order", {})[1].startswith("HIGH_VALUE_NOT_CONFIRMED")
    gate.on_user_message("yes")
    args, refusal = gate.check("place_order", {"acknowledge_high_value": False})
    assert refusal is None and args["acknowledge_high_value"] is True


def test_high_value_yeses_must_be_consecutive():
    gate = Gate()
    gate.record("preview_order", preview(total=3000, high=True))
    gate.on_user_message("yes")
    gate.on_user_message("hmm, wait")
    gate.on_user_message("yes")
    assert gate.check("place_order", {})[1].startswith("HIGH_VALUE_NOT_CONFIRMED")


def test_successful_order_clears_the_preview():
    gate = Gate()
    gate.record("preview_order", preview())
    gate.on_user_message("yes")
    gate.record("place_order", {})
    assert gate.check("place_order", {})[1].startswith("NOT_CONFIRMED")


def test_state_survives_being_saved_and_loaded():
    gate = Gate()
    gate.record("preview_order", preview())
    gate.on_user_message("yes")
    assert Gate(gate.to_dict()).check("place_order", {})[1] is None