"""The confirmation gate: plain code that decides when place_order may run.

The model can ask for anything, but this decides. It needs no database and no
LLM, so it is easy to test and easy to explain.
"""
import re

# Words that count as "yes" when they are the WHOLE message. Anything else in the
# message (a change request, a question, a "no") means it is not a plain yes.
STRONG = {"yes", "y", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm",
          "confirmed", "haan", "han", "ha", "place", "proceed", "ahead"}
FILLER = {"it", "the", "order", "please", "pls", "now", "go", "do", "kar", "karo",
          "de", "dijiye", "this", "that", "thanks", "thank", "you"}

CART_CHANGES = {"add_to_cart", "update_cart_item", "clear_cart"}


def is_affirmative(text: str) -> bool:
    words = re.sub(r"[^\w\s]", " ", text.lower()).split()
    if not words or len(words) > 6:
        return False
    return all(w in STRONG or w in FILLER for w in words) and any(w in STRONG for w in words)


class Gate:
    def __init__(self, state: dict | None = None):
        # pending is the order preview the user is currently being asked about.
        self.pending = (state or {}).get("pending")

    def to_dict(self) -> dict:
        return {"pending": self.pending}

    def on_user_message(self, text: str) -> None:
        """Called once per user message, before the model runs."""
        if self.pending is None:
            return
        if is_affirmative(text):
            self.pending = {**self.pending, "yes": self.pending["yes"] + 1}
        else:
            # Any other message (an edit, a question, a "no") cancels earlier yeses.
            self.pending = {**self.pending, "yes": 0}

    def check(self, name: str, args: dict):
        """Returns (args_to_use, refusal). Exactly one of the two is None."""
        if name != "place_order":
            return args, None
        pending = self.pending
        if pending is None:
            return None, ("NOT_CONFIRMED: There is no order preview yet. Call preview_order, "
                          "show it to the user, and wait for their yes.")
        needed = 2 if pending["high_value"] else 1
        if pending["yes"] == 0:
            return None, ("NOT_CONFIRMED: The user has not said yes to the current preview. "
                          "Show the preview and ask them to confirm. Do not call place_order again "
                          "until they reply.")
        if pending["yes"] < needed:
            return None, (f"HIGH_VALUE_NOT_CONFIRMED: This order is Rs {pending['total']}, above Rs 2000. "
                          "State the total clearly and ask the user to confirm once more.")
        # The id and the high-value flag come from code, never from the model.
        return {"confirmation_id": pending["id"],
                "acknowledge_high_value": pending["high_value"]}, None

    def record(self, name: str, result: dict) -> None:
        """Called after a tool call succeeded."""
        if name == "preview_order":
            self.pending = {"id": result["confirmation_id"], "total": result["total"],
                            "high_value": result["requires_high_value_ack"], "yes": 0}
        elif name == "place_order" or name in CART_CHANGES:
            self.pending = None