import json
from pathlib import Path

from sqlalchemy import insert, select

from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"
BATCH = 500


def main():
    Base.metadata.create_all(engine)
    # Restaurants first, because each dish points at a restaurant.
    for model, filename in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
        rows = json.loads((DATA / filename).read_text(encoding="utf-8"))
        with SessionLocal() as db:
            have = set(db.scalars(select(model.id)))
        new = [row for row in rows if row["id"] not in have]
        for start in range(0, len(new), BATCH):
            # A fresh session and a commit per batch: progress is saved as we go.
            with SessionLocal() as db:
                db.execute(insert(model), new[start:start + BATCH])
                db.commit()
            print(f"{model.__tablename__}: {min(start + BATCH, len(new))}/{len(new)}")
        print(f"{model.__tablename__}: {len(new)} added, {len(have)} already there")


if __name__ == "__main__":
    main()