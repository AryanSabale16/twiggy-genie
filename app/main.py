from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from . import auth
from .api import chat, routes
from .db import Base, engine
from .mcp_server import build_mcp_app, mcp
from .services.errors import ServiceError

NOT_FOUND = {"RESTAURANT_NOT_FOUND", "DISH_NOT_FOUND", "ORDER_NOT_FOUND", "ITEM_NOT_IN_CART"}

# Must be built before the app starts: this creates mcp.session_manager.
mcp_app = build_mcp_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(routes.router)
app.include_router(routes.router)
app.include_router(chat.router)


@app.exception_handler(ServiceError)
async def service_error_handler(request, exc: ServiceError):
    status = 404 if exc.code in NOT_FOUND else 400
    return JSONResponse(status_code=status, content={"error": {"code": exc.code, "message": exc.message}})

@app.get("/health")
def health():
    return {"status": "ok"}

# Last, because a mount at "/" matches every path the routes above did not.
app.mount("/", mcp_app)