import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Load .env from the project root (the folder above app/), whatever the current directory is.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

url = os.getenv("DATABASE_URL", "sqlite:///twiggy.db").strip().strip("'\"")
# Neon gives postgresql://, but SQLAlchemy needs to be told to use psycopg 3.
url = url.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(url, pool_pre_ping=True)  # reconnects if Neon went to sleep
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as db:
        yield db