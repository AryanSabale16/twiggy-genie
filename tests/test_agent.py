import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from google.genai import types
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.db as database
import app.main as main
from app.agent.llm import clean_schema
from app.agent.loop import get_or_create_conversation, load, run_turn
from app.api.chat import get_llm
from app.db import Base, get_db
from app.mcp_server import mcp
from app.models import Conversation, Dish, Order, Restaurant, User
from app.services.errors import ServiceError


def make_dish(id, allergens=(), price=200):
    return Dish(
        id=id, restaurant_id="R1", name=f"Dish {id}", veg_type="veg",
        jain_friendly=False, spice_level=2, allergens=list(allergens),
        price=price, prep_minutes=15, rating=4.0,
    )


# ---------- a scripted stand-in for Gemini ----------

def call(name, signature=None, **args):
    part = types.Part(function_call=types.FunctionCall(name=name, args=args), thought_signature=signature)
    return types.Content(role="model", parts=[part])


def say(text):
    return types.Content(role="model", parts=[types.Part.from_text(text=text)])


class FakeLLM:
    """Replays a fixed list of model turns, one per step."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.seen = []

    async def step(self, system, contents, declarations):
        self.seen.append(list(contents))
        turn = self.turns.pop(0)
        for part in turn.parts:
            if part.text:
                yield ("text", part.text)
        yield ("done", turn, {"input": 10, "output": 5})


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("ENFORCE_HOURS", "false")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    with Session() as db:
        db.add_all([
            Restaurant(id="R1", name="Place R1", city="Pune", cuisine="Chinese", description="x",
                       lat=18.5, lng=73.8, rating=4.5, open_hours="10:00-23:00", is_open=True, price_band=2),
            make_dish("D1"), make_dish("D2", ["peanut"]), make_dish("D4", price=1500),
            User(id=1, email=None, password_hash=None, diet="veg", allergens=["peanut"],
                 city="Pune", address="12 MG Road", budget=500),
            User(id=2, email=None, password_hash=None, diet="veg", allergens=[],
                 city="Pune", address="", budget=500),
        ])
        db.commit()
    monkeypatch.setattr(database, "SessionLocal", Session)

    def override():
        with Session() as db:
            yield db

    main.app.dependency_overrides[get_db] = override
    yield Session
    main.app.dependency_overrides.clear()


def turn(llm, message, conversation_id, user_id=1):
    async def collect():
        return [event async for event in run_turn(llm, user_id, conversation_id, message)]
    return asyncio.run(collect())


def results(events, name):
    return [e for e in events if e["type"] == "tool_result" and e["name"] == name]


def orders(Session):
    with Session() as db:
        return db.scalars(select(Order)).all()


# ---------- the loop ----------

def test_order_over_two_turns_and_code_supplies_the_confirmation_id(env):
    conversation = get_or_create_conversation(1, None)
    first = FakeLLM(call("add_to_cart", dish_id="D1", quantity=2), call("preview_order"), say("Shall I place it?"))
    events = turn(first, "two of dish D1", conversation)
    assert orders(env) == []
    assert [e["type"] for e in events][-2:] == ["text", "done"]

    second = FakeLLM(call("place_order", confirmation_id="MADE-UP-BY-MODEL"), say("Placed!"))
    events = turn(second, "yes", conversation)
    assert results(events, "place_order")[0]["ok"] is True
    assert len(orders(env)) == 1 and orders(env)[0].total == 400


def test_model_cannot_place_in_the_same_turn_as_the_preview(env):
    conversation = get_or_create_conversation(1, None)
    llm = FakeLLM(call("add_to_cart", dish_id="D1"), call("preview_order"),
                  call("place_order", confirmation_id="x"), say("Sorry, I need your yes first."))
    events = turn(llm, "order D1", conversation)
    refused = results(events, "place_order")[0]
    assert refused["ok"] is False and refused["blocked"] is True
    assert refused["result"].startswith("NOT_CONFIRMED")
    assert orders(env) == []


def test_a_message_that_is_not_a_plain_yes_does_not_confirm(env):
    conversation = get_or_create_conversation(1, None)
    turn(FakeLLM(call("add_to_cart", dish_id="D1"), call("preview_order"), say("Place it?")), "order D1", conversation)
    llm = FakeLLM(call("place_order", confirmation_id="x"), say("Okay, I will change it first."))
    events = turn(llm, "yes but make it three", conversation)
    assert results(events, "place_order")[0]["blocked"] is True
    assert orders(env) == []


def test_high_value_order_needs_two_yeses(env):
    conversation = get_or_create_conversation(1, None)
    turn(FakeLLM(call("add_to_cart", dish_id="D4", quantity=2), call("preview_order"), say("Place it?")),
         "two of D4", conversation)

    one = turn(FakeLLM(call("place_order"), say("That is Rs 3000. Confirm again?")), "yes", conversation)
    assert results(one, "place_order")[0]["result"].startswith("HIGH_VALUE_NOT_CONFIRMED")
    assert orders(env) == []

    two = turn(FakeLLM(call("place_order"), say("Done.")), "yes", conversation)
    assert results(two, "place_order")[0]["ok"] is True
    assert orders(env)[0].total == 3000


def test_allergen_refusal_reaches_the_model_and_the_cart_stays_empty(env):
    conversation = get_or_create_conversation(1, None)
    events = turn(FakeLLM(call("add_to_cart", dish_id="D2"), say("That has peanut.")), "order D2", conversation)
    refused = results(events, "add_to_cart")[0]
    assert refused["ok"] is False and "ALLERGEN_CONFLICT" in refused["result"]
    assert not any(e["type"] == "cart" for e in events)


def test_cart_event_follows_a_cart_change(env):
    conversation = get_or_create_conversation(1, None)
    events = turn(FakeLLM(call("add_to_cart", dish_id="D1", quantity=3), say("Added.")), "3 of D1", conversation)
    cart = next(e for e in events if e["type"] == "cart")["cart"]
    assert cart["total"] == 600 and cart["item_count"] == 3


def test_unknown_tool_is_reported_not_crashed(env):
    conversation = get_or_create_conversation(1, None)
    events = turn(FakeLLM(call("delete_everything"), say("Sorry.")), "hi", conversation)
    assert results(events, "delete_everything")[0]["ok"] is False


def test_history_and_thought_signatures_are_stored_and_replayed(env):
    conversation = get_or_create_conversation(1, None)
    turn(FakeLLM(call("view_cart", signature=b"\x00sig\xff"), say("Your cart is empty.")), "what is in my cart", conversation)
    with env() as db:
        saved = [load(c) for c in db.get(Conversation, conversation).history]
    assert [c.role for c in saved] == ["user", "model", "user", "model"]
    assert saved[1].parts[0].thought_signature == b"\x00sig\xff"

    second = FakeLLM(say("Anything else?"))
    turn(second, "thanks", conversation)
    replayed = second.seen[0]
    assert replayed[1].parts[0].thought_signature == b"\x00sig\xff"
    assert replayed[-1].parts[0].text == "thanks"


def test_a_conversation_belongs_to_one_user(env):
    conversation = get_or_create_conversation(1, None)
    with pytest.raises(ServiceError):
        get_or_create_conversation(2, conversation)


def test_tool_schemas_are_cleaned_for_gemini(env):
    tools = asyncio.run(mcp.list_tools())
    banned = {"title", "default", "anyOf", "exclusiveMinimum", "exclusiveMaximum"}

    def keys(node):
        if isinstance(node, dict):
            for key, value in node.items():
                yield key
                yield from keys(list(value.values()) if key == "properties" else value)
        elif isinstance(node, list):
            for item in node:
                yield from keys(item)

    for tool in tools:
        assert not (banned & set(keys(clean_schema(tool.inputSchema)))), tool.name
    search = clean_schema(next(t for t in tools if t.name == "search_restaurants").inputSchema)
    assert search["properties"]["max_price"]["type"] == "integer"
    assert search["properties"]["min_rating"]["maximum"] == 5


# ---------- the HTTP endpoint ----------

def sse(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_chat_endpoint_streams_events(env):
    fake = FakeLLM(call("view_cart"), say("Your cart is empty."))
    main.app.dependency_overrides[get_llm] = lambda: fake
    try:
        client = TestClient(main.app)
        token = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post("/api/chat", json={"message": "hello"}, headers=headers)
        events = sse(response)
        assert events[0]["type"] == "conversation"
        assert [e["type"] for e in events[1:]] == ["tool_call", "tool_result", "text", "done"]
        # unauthenticated and foreign conversations are refused
        assert client.post("/api/chat", json={"message": "hi"}).status_code in (401, 403)
        assert client.post("/api/chat", json={"message": "hi", "conversation_id": "nope"}, headers=headers).status_code == 404
    finally:
        main.app.dependency_overrides.pop(get_llm, None)