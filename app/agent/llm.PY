"""Gemini adapter: turns MCP tool definitions into Gemini tools and streams one model step."""
import asyncio
import os

from google import genai
from google.genai import errors, types

DROP_KEYS = {"title", "default", "exclusiveMinimum", "exclusiveMaximum", "additionalProperties", "$schema"}


def clean_schema(node):
    """Reduce a JSON Schema to the simple subset Gemini accepts for tool arguments."""
    if isinstance(node, list):
        return [clean_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    if "anyOf" in node:
        options = [o for o in node["anyOf"] if o.get("type") != "null"]
        if len(options) == 1:  # Optional[X] becomes just X
            rest = {k: v for k, v in node.items() if k != "anyOf"}
            return clean_schema({**rest, **options[0]})
    cleaned = {}
    for key, value in node.items():
        if key in DROP_KEYS:
            continue
        if key == "properties":  # field names are data, not schema keywords
            cleaned[key] = {name: clean_schema(sub) for name, sub in value.items()}
        else:
            cleaned[key] = clean_schema(value)
    return cleaned


def tool_declarations(mcp_tools) -> list[types.FunctionDeclaration]:
    return [
        types.FunctionDeclaration(
            name=tool.name,
            description=tool.description or "",
            parameters_json_schema=clean_schema(tool.inputSchema),
        )
        for tool in mcp_tools
    ]


def _usage(meta) -> dict:
    if meta is None:
        return {"input": 0, "output": 0}
    output = (meta.candidates_token_count or 0) + (getattr(meta, "thoughts_token_count", 0) or 0)
    return {"input": meta.prompt_token_count or 0, "output": output}


class GeminiLLM:
    def __init__(self, api_key: str, model: str):
        self.client = genai.Client(api_key=api_key)
        self.model = model

    async def step(self, system: str, contents: list, declarations: list):
        """Async generator: yields ("text", delta) as it streams, then ("done", Content, usage)."""
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            # We run the tool loop ourselves, so the confirmation gate sits in between.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        for attempt in range(3):
            parts, usage, started = [], None, False
            try:
                stream = await self.client.aio.models.generate_content_stream(
                    model=self.model, contents=contents, config=config)
                async for chunk in stream:
                    if chunk.usage_metadata:
                        usage = chunk.usage_metadata
                    candidate = chunk.candidates[0] if chunk.candidates else None
                    if not candidate or not candidate.content or not candidate.content.parts:
                        continue
                    for part in candidate.content.parts:
                        started = True
                        parts.append(part)  # kept as received: signatures live inside parts
                        if part.text and not part.thought:
                            yield ("text", part.text)
                break
            except errors.APIError as err:
                # Rate limit or overload before anything streamed: wait and try again.
                if started or err.code not in (429, 500, 503) or attempt == 2:
                    raise
                await asyncio.sleep(3 * (attempt + 1))
        kept = [p for p in parts if p.function_call or p.thought_signature or p.text]
        yield ("done", types.Content(role="model", parts=kept), _usage(usage))


def build_llm() -> GeminiLLM | None:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    return GeminiLLM(key, os.getenv("GEMINI_MODEL", "gemini-3.7-flash"))