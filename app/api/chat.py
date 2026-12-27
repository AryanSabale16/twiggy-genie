import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..agent import llm as llm_module
from ..agent.loop import get_or_create_conversation, run_turn
from ..auth import current_user
from ..models import User
from ..services.errors import ServiceError

router = APIRouter(prefix="/api", tags=["genie"])

_llm = None


def get_llm():
    global _llm
    if _llm is None:
        _llm = llm_module.build_llm()
    if _llm is None:
        raise HTTPException(503, "Genie is not configured: GEMINI_API_KEY is missing.")
    return _llm


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


@router.post("/chat")
async def chat(body: ChatIn, user: User = Depends(current_user), llm=Depends(get_llm)):
    try:
        conversation_id = get_or_create_conversation(user.id, body.conversation_id)
    except ServiceError as err:
        raise HTTPException(404, err.message)
    user_id = user.id

    async def events():
        yield {"type": "conversation", "id": conversation_id}
        try:
            async for event in run_turn(llm, user_id, conversation_id, body.message):
                yield event
        except Exception as err:  # the stream has started, so report the failure as an event
            yield {"type": "error", "message": f"Genie hit a problem: {type(err).__name__}"}
            yield {"type": "done", "usage": {}}

    async def sse():
        async for event in events():
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})