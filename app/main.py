from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from . import auth
from .api import routes
from .db import Base, engine
from .services.errors import ServiceError

NOT_FOUND = {"RESTAURANT_NOT_FOUND", "DISH_NOT_FOUND", "ORDER_NOT_FOUND", "ITEM_NOT_IN_CART"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(routes.router)


@app.exception_handler(ServiceError)
async def service_error_handler(request, exc: ServiceError):
    status = 404 if exc.code in NOT_FOUND else 400
    return JSONResponse(
        status_code=status,
        content={"error": {"code": exc.code, "message": exc.message}},
    )