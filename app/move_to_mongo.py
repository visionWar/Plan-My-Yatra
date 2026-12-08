"""Copy everything from the local SQLite file into MongoDB:  python -m app.move_to_mongo

Set MONGODB_URI in .env first. The SQLite file is only read, never changed.
Sign-ins are not copied, so everyone signs in once more.
"""

import sys

from sqlmodel import Session

from . import config, db, storage

COPY = (db.User, db.Guide, db.Vehicle, db.Booking, db.Review, db.ChatMessage)


def copy(source: storage.Store, target: storage.MongoStore) -> dict[str, tuple[int, int]]:
    """Returns {collection: (rows read, documents now there)}."""
    result = {}
    for model in COPY:
        name = storage.COLLECTIONS[model][0]
        rows = source.find(model)
        for row in rows:
            target.save(model.model_validate(row.model_dump()))
        if rows:  # carry on numbering after the highest copied number
            target.database["counters"].replace_one(
                {"_id": name}, {"value": max(row.id for row in rows)}, upsert=True)
        result[name] = (len(rows), target.database[name].count_documents({}))
    return result


def main() -> None:
    if not config.MONGODB_URI:
        sys.exit("Add MONGODB_URI to the .env file first (see README, 'Use MongoDB').")
    db.init_db()  # an older SQLite file gets the newer columns before it is read
    storage.init()
    target = storage.MongoStore(storage.mongo_database())
    if target.database["users"].count_documents({}) and "--again" not in sys.argv:
        sys.exit("MongoDB already has accounts. Copying again would overwrite newer changes with the old file.\n"
                 "If you really want that, run: python -m app.move_to_mongo --again")
    with Session(db.engine) as session:
        counts = copy(storage.SqlStore(session), target)
    for name, (read, there) in counts.items():
        print(f"{name:15} {read:4} copied, {there:4} in MongoDB")
    if any(there < read for read, there in counts.values()):
        sys.exit("Some records did not arrive. Run it again with --again.")
    print("Done. Start the app with: python run.py")


if __name__ == "__main__":
    main()
