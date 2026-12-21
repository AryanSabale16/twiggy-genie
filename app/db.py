import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# SQLite is the fallback so you can run locally before setting up Neon.
url = os.getenv("DATABASE_URL", "sqlite:///twiggy.db")
# Neon gives postgresql://, but SQLAlchemy needs to be told to use psycopg 3.
url = url.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(url, pool_pre_ping=True)  # reconnects if Neon went to sleep
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as db:
        yield db
