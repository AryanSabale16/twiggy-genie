"""Check the Gemini key, list usable models, and test one tool-calling round trip.

    python -m scripts.gemini_check                  # list Flash models for your key
    python -m scripts.gemini_check MODEL_NAME       # run the tool-calling test
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

KEY = os.getenv("GEMINI_API_KEY", "").strip()
if not KEY:
    sys.exit("GEMINI_API_KEY is missing. Add a line GEMINI_API_KEY=... to your .env file.")

client = genai.Client(api_key=KEY)

ADD_TO_CART = types.FunctionDeclaration(
    name="add_to_cart",
    description="Add a dish to the user's cart.",
    parameters_json_schema={
        "type": "object",
        "properties": {
            "dish_id": {"type": "string", "description": "e.g. D0404"},
            "quantity": {"type": "integer", "minimum": 1, "maximum": 50},
        },
        "required": ["dish_id"],
    },
)


def list_models():
    for model in client.models.list():
        name = model.name.removeprefix("models/")
        actions = model.supported_actions or []
        if "flash" in name and "generateContent" in actions:
            print(name)


def tool_test(model_name):
    config = types.GenerateContentConfig(
        system_instruction="You help order food. Use the tools you are given.",
        tools=[types.Tool(function_declarations=[ADD_TO_CART])],
        # We run the loop ourselves, so the SDK must not call tools for us.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    contents = [types.Content(role="user", parts=[types.Part.from_text(text="Add 2 of dish D0404 to my cart")])]

    response = client.models.generate_content(model=model_name, contents=contents, config=config)
    calls = response.function_calls or []
    print("model asked for:", [(c.name, dict(c.args)) for c in calls])
    if not calls:
        print("No tool call came back. Text was:", response.text)
        return

    # Keep the model's turn exactly as received: it carries the thought signature.
    contents.append(response.candidates[0].content)
    signed = any(p.thought_signature for p in response.candidates[0].content.parts)
    print("thought signature present:", signed)

    contents.append(types.Content(role="user", parts=[
        types.Part.from_function_response(name=c.name, response={"result": {"item_count": 2, "total": 300}})
        for c in calls
    ]))
    final = client.models.generate_content(model=model_name, contents=contents, config=config)
    print("final answer:", final.text)
    print("OK: tool calling works with", model_name)


try:
    if len(sys.argv) > 1:
        tool_test(sys.argv[1])
    else:
        list_models()
except errors.APIError as err:
    sys.exit(f"Gemini API error {err.code}: {err.message}")