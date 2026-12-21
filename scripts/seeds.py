import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"


def main():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for model, filename in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
            rows = json.loads((DATA / filename).read_text(encoding="utf-8"))
            existing = db.scalars(select(model)).all()
            for row in rows:
                db.merge(model(**row))
            db.flush()
            print(f"{model.__tablename__}: {len(rows)}")
        db.commit()


if __name__ == "__main__":
    main()