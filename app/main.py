from fastapi import FastAPI

from . import auth
from .db import Base, engine

# Creates missing tables. It does not alter existing ones.
Base.metadata.create_all(engine)

app = FastAPI(title="Twiggy")
app.include_router(auth.router)
