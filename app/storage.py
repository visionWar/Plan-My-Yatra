"""Where records are kept: MongoDB when MONGODB_URI is set, otherwise the local SQLite file.

The rules in services.py talk only to a Store, so they are the same for both. A filter is
written as keyword arguments: a plain value means "equals", a list or tuple means "one of".
Sorting takes field names, with "-" in front for largest first.
"""

from contextlib import contextmanager
from datetime import date, datetime

from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from . import config, db

# table -> (collection name, the field that identifies a record)
COLLECTIONS = {
    db.User: ("users", "id"),
    db.AuthToken: ("auth_tokens", "token"),
    db.Guide: ("guides", "id"),
    db.Vehicle: ("vehicles", "id"),
    db.Booking: ("bookings", "id"),
    db.Review: ("reviews", "id"),
    db.ChatMessage: ("chat_messages", "id"),
    db.PendingAction: ("pending_actions", "session_id"),
}

# What MongoDB must keep unique or find quickly: (table, field, unique)
INDEXES = [
    (db.User, "username", True), (db.Vehicle, "number_plate", True), (db.Review, "booking_id", True),
    (db.AuthToken, "user_id", False), (db.Booking, "user_id", False), (db.Booking, "guide_id", False),
    (db.Booking, "vehicle_id", False), (db.ChatMessage, "session_id", False),
]


class Duplicate(Exception):
    """A username, vehicle number or review that already exists."""


class Store:
    """get one by its key, find many, save (add or change) and delete."""

    name = ""

    def get(self, model, key):
        raise NotImplementedError

    def find(self, model, sort: tuple[str, ...] = (), **where) -> list:
        raise NotImplementedError

    def save(self, record):
        """Returns the saved record, with its number filled in if it is new."""
        raise NotImplementedError

    def delete(self, record) -> None:
        raise NotImplementedError

    def one(self, model, **where):
        found = self.find(model, **where)
        return found[0] if found else None


class SqlStore(Store):
    name = "sqlite"

    def __init__(self, session: Session):
        self.session = session

    def get(self, model, key):
        return None if key is None else self.session.get(model, key)

    def find(self, model, sort: tuple[str, ...] = (), **where) -> list:
        query = select(model)
        for field, value in where.items():
            column = getattr(model, field)
            query = query.where(column.in_(value) if isinstance(value, (list, tuple, set)) else column == value)
        for field in sort:
            column = getattr(model, field.lstrip("-"))
            query = query.order_by(column.desc() if field.startswith("-") else column)
        return list(self.session.exec(query).all())

    def save(self, record):
        try:
            saved = self.session.merge(record)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise Duplicate from None
        self.session.refresh(saved)
        return saved

    def delete(self, record) -> None:
        self.session.delete(record)
        self.session.commit()


def _stored(value):
    """MongoDB has date-and-time but no plain date, so a date is stored (and searched) as text."""
    return value.isoformat() if isinstance(value, date) and not isinstance(value, datetime) else value


def _to_document(record) -> dict:
    return {field: _stored(value) for field, value in record.model_dump().items()}


class MongoStore(Store):
    name = "mongodb"

    def __init__(self, database):
        self.database = database

    def _of(self, model):
        return self.database[COLLECTIONS[model][0]]

    def _record(self, model, document):
        if document is None:
            return None
        return model.model_validate({k: v for k, v in document.items() if k != "_id"})

    def get(self, model, key):
        return None if key is None else self._record(model, self._of(model).find_one({"_id": key}))

    def find(self, model, sort: tuple[str, ...] = (), **where) -> list:
        key = COLLECTIONS[model][1]
        query = {}
        for field, value in where.items():
            query["_id" if field == key else field] = (
                {"$in": [_stored(v) for v in value]} if isinstance(value, (list, tuple, set)) else _stored(value))
        found = self._of(model).find(query)
        order = [("_id" if f.lstrip("-") == key else f.lstrip("-"), DESCENDING if f.startswith("-") else ASCENDING)
                 for f in sort]
        if order:
            found = found.sort(order)
        return [self._record(model, document) for document in found]

    def _next_number(self, name: str) -> int:
        """1, 2, 3... like a table's id column, so booking and listing numbers stay short."""
        counter = self.database["counters"].find_one_and_update(
            {"_id": name}, {"$inc": {"value": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
        return counter["value"]

    def save(self, record):
        model = type(record)
        name, key = COLLECTIONS[model]
        if getattr(record, key) is None:
            setattr(record, key, self._next_number(name))
        try:
            self._of(model).replace_one({"_id": getattr(record, key)}, _to_document(record), upsert=True)
        except DuplicateKeyError:
            raise Duplicate from None
        return record

    def delete(self, record) -> None:
        model = type(record)
        self._of(model).delete_one({"_id": getattr(record, COLLECTIONS[model][1])})

    def create_indexes(self) -> None:
        for model, field, unique in INDEXES:
            self._of(model).create_index(field, unique=unique)


_client = None  # one connection pool for the whole program


def mongo_database():
    global _client
    if _client is None:
        _client = MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=8000, appname="plan-my-yatra")
    return _client[config.MONGODB_DB]


def current() -> str:
    return "mongodb" if config.MONGODB_URI else "sqlite"


def init() -> None:
    """Get the database ready. Nothing is pre-filled."""
    if not config.MONGODB_URI:
        db.init_db()
        return
    try:
        MongoStore(mongo_database()).create_indexes()
    except PyMongoError as error:
        # The message can contain the address with the password, so only its kind is shown.
        raise SystemExit(f"MongoDB is not reachable ({type(error).__name__}). Check MONGODB_URI in .env, "
                         "your internet, and the allowed IP list in MongoDB Atlas.") from None


@contextmanager
def open_store():
    if config.MONGODB_URI:
        yield MongoStore(mongo_database())
        return
    with Session(db.engine) as session:
        yield SqlStore(session)


def get_store():
    """For FastAPI: one Store for each request."""
    with open_store() as store:
        yield store
