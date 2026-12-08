"""The shape of every record, and the SQLite side of storing them (see storage.py for MongoDB)."""

import hashlib
import secrets
from datetime import date, datetime
from pathlib import Path

from pydantic import NaiveDatetime
from sqlalchemy import inspect, text
from sqlmodel import Field, SQLModel, create_engine

from . import config


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    password_hash: str
    salt: str
    role: str = "tourist"  # tourist, guide or admin
    phone: str = ""  # shown to a partner only after they accept a request
    name: str = ""
    gender: str = ""
    age: int | None = None
    email: str = ""
    account_type: str = "tourist"  # what they said they are: tourist, guide or driver. Gives no rights.
    wants_reset: bool = False  # pressed "Forgot password?", waiting for the admin


class AuthToken(SQLModel, table=True):
    token: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    expires_at: NaiveDatetime | None = None  # none (from an older version) counts as expired


class Guide(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int | None = Field(default=None, foreign_key="user.id")
    name: str
    city: str = Field(index=True)
    languages: str
    specialities: str
    rate_per_day_inr: int
    rating: float = 0.0
    bio: str = ""
    phone: str = ""
    verified: bool = False
    removed: bool = False  # taken down by an admin, kept for old bookings
    available: bool = True  # the guide's own switch: off hides them from travellers


class Vehicle(SQLModel, table=True):
    """A taxi, jeep or traveller that a local owner hires out, with its driver."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    owner_name: str
    vehicle_type: str
    number_plate: str = Field(unique=True)
    seats: int
    city: str = Field(index=True)
    routes: str = ""
    rate_per_day_inr: int
    rating: float = 0.0
    phone: str
    verified: bool = False
    removed: bool = False
    available: bool = True


class Booking(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    kind: str  # guide or vehicle (stays come later)
    reference: str
    title: str
    travel_date: date
    travellers: int = 1
    amount: int
    status: str = "requested"  # requested, accepted, declined, completed, cancelled
    guide_id: int | None = Field(default=None, foreign_key="guide.id")
    vehicle_id: int | None = Field(default=None, foreign_key="vehicle.id")
    details: str = ""  # pick-up and drop for a vehicle
    created_at: NaiveDatetime = Field(default_factory=datetime.now)


class Review(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    booking_id: int = Field(foreign_key="booking.id", unique=True)
    stars: int
    text: str = ""


class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    user_id: int | None = None
    role: str  # user or model
    content: str
    steps_json: str = "[]"


class PendingAction(SQLModel, table=True):
    """Something the agent wants to do, waiting for the user's "yes"."""

    session_id: str = Field(primary_key=True)
    user_id: int
    action: str  # book or cancel
    payload_json: str
    summary: str


def make_engine(url: str):
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url)


engine = make_engine(config.DATABASE_URL)


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def new_user(username: str, password: str, role: str = "tourist") -> User:
    salt = secrets.token_hex(16)
    return User(username=username, salt=salt, password_hash=hash_password(password, salt), role=role)


def init_db(bind=None) -> None:
    """Create the tables. Nothing is pre-filled: every account and guide is a real sign-up."""
    bind = bind or engine
    SQLModel.metadata.create_all(bind)
    # create_all never changes a table that exists, so add the newer columns to an older database.
    added = {
        "authtoken": (("expires_at", "TIMESTAMP"),),
        "user": (("phone", "VARCHAR NOT NULL DEFAULT ''"), ("name", "VARCHAR NOT NULL DEFAULT ''"),
                 ("gender", "VARCHAR NOT NULL DEFAULT ''"), ("age", "INTEGER"),
                 ("email", "VARCHAR NOT NULL DEFAULT ''"), ("account_type", "VARCHAR NOT NULL DEFAULT 'tourist'"),
                 ("wants_reset", "BOOLEAN NOT NULL DEFAULT FALSE")),
        "booking": (("vehicle_id", "INTEGER"), ("details", "VARCHAR NOT NULL DEFAULT ''")),
        "guide": (("removed", "BOOLEAN NOT NULL DEFAULT FALSE"), ("available", "BOOLEAN NOT NULL DEFAULT TRUE")),
        "vehicle": (("removed", "BOOLEAN NOT NULL DEFAULT FALSE"), ("available", "BOOLEAN NOT NULL DEFAULT TRUE")),
    }
    for table, columns in added.items():
        have = {column["name"] for column in inspect(bind).get_columns(table)}
        with bind.begin() as connection:
            for name, kind in columns:
                if name not in have:
                    connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {name} {kind}'))
