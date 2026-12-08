"""Business rules. The API and the agent both go through here, so the rules live in one place."""

import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta

from . import config, knowledge
from .config import MAX_TRAVELLERS
from .db import AuthToken, Booking, Guide, Review, User, Vehicle, hash_password, new_user
from .storage import Duplicate, Store

ACTIVE = ("requested", "accepted")
TAKEN_UP = ("accepted", "completed")
VEHICLE_TYPES = ("Taxi car", "SUV or jeep", "Tempo Traveller", "Mini bus")
ACCOUNT_TYPES = ("tourist", "guide", "driver")
GENDERS = ("Female", "Male", "Other", "Prefer not to say")


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---- accounts -------------------------------------------------------------

def _free_username(store: Store, username: str) -> str:
    username = username.strip().lower()
    if len(username) < 3 or not username.isalnum():
        raise ServiceError("Username needs at least 3 letters or numbers.")
    if store.one(User, username=username):
        raise ServiceError("That username is taken.", 409)
    return username


def _good_password(password: str) -> None:
    if len(password) < 8:
        raise ServiceError("Password needs at least 8 characters.")


def _good_details(account_type: str, name: str, gender: str, age: int, phone: str, email: str) -> dict:
    name, email = " ".join(name.split()), email.strip().lower()
    if account_type not in ACCOUNT_TYPES:
        raise ServiceError("Choose tourist, guide or driver.")
    if not 2 <= len(name) <= 60:
        raise ServiceError("Add your name.")
    if gender not in GENDERS:
        raise ServiceError("Choose your gender.")
    youngest = 13 if account_type == "tourist" else 18
    if not youngest <= age <= 110:
        raise ServiceError(f"Age must be between {youngest} and 110.")
    if len(email) > 100 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ServiceError("Add a real email address.")
    return dict(account_type=account_type, name=name, gender=gender, age=age, phone=_good_phone(phone), email=email)


def register(store: Store, username: str, password: str, details: dict | None = None) -> User:
    """The API always passes details. Without them is only for tests and the evaluation script."""
    _good_password(password)
    details = _good_details(**details) if details else {}
    username = _free_username(store, username)
    user = new_user(username, password)
    user.sqlmodel_update(details)
    try:
        return store.save(user)
    except Duplicate:  # two people took the same name at the same moment
        raise ServiceError("That username is taken.", 409) from None


# username -> times of recent sign-in attempts. Kept in memory, so a restart clears it.
_attempts: dict[str, list[float]] = {}
_attempts_lock = threading.Lock()


def _count_attempt(username: str) -> None:
    """Counted before the password is checked, so many tries sent at once cannot slip through."""
    now, window = time.monotonic(), config.LOGIN_WINDOW_MINUTES * 60
    with _attempts_lock:
        if len(_attempts) > 1000:  # forget old names so made-up ones cannot fill the memory
            for name in [n for n, times in _attempts.items() if now - times[-1] >= window]:
                del _attempts[name]
        recent = [t for t in _attempts.get(username, []) if now - t < window]
        if len(recent) >= config.LOGIN_ATTEMPTS:
            raise ServiceError(f"Too many wrong passwords. Try again in {config.LOGIN_WINDOW_MINUTES} minutes.", 429)
        _attempts[username] = recent + [now]


def login(store: Store, username: str, password: str) -> tuple[str, User]:
    username = username.strip().lower()
    _count_attempt(username)
    user = store.one(User, username=username)
    if not user or not secrets.compare_digest(user.password_hash, hash_password(password, user.salt)):
        raise ServiceError("Wrong username or password.", 401)
    with _attempts_lock:
        _attempts.pop(username, None)
    if user.wants_reset:  # they remembered it
        user.wants_reset = False
        user = store.save(user)
    now = datetime.now()
    for old in store.find(AuthToken, user_id=user.id):
        if not old.expires_at or old.expires_at <= now:
            store.delete(old)
    token = secrets.token_urlsafe(32)
    store.save(AuthToken(token=token, user_id=user.id, expires_at=now + timedelta(hours=config.SESSION_HOURS)))
    return token, store.get(User, user.id)


def _check_current_password(user: User, password: str) -> None:
    """Asked again before any account change, with the same limit on wrong tries as signing in."""
    name = user.username
    _count_attempt(name)
    if not secrets.compare_digest(user.password_hash, hash_password(password, user.salt)):
        raise ServiceError("Your current password is wrong.")  # not 401: they are still signed in
    with _attempts_lock:
        _attempts.pop(name, None)


def change_username(store: Store, user: User, current_password: str, new_username: str) -> User:
    """Bookings and listings point at the account's number, so they all stay."""
    _check_current_password(user, current_password)
    user.username = _free_username(store, new_username)
    return store.save(user)


def set_password(store: Store, user: User, password: str, keep_token: str = "") -> None:
    """Saves a new password and ends every sign-in except the one given."""
    _good_password(password)
    user.salt = secrets.token_hex(16)
    user.password_hash = hash_password(password, user.salt)
    user.wants_reset = False
    store.save(user)
    for row in store.find(AuthToken, user_id=user.id):
        if row.token != keep_token:
            store.delete(row)


def change_password(store: Store, user: User, current_password: str, new_password: str, token: str) -> None:
    _check_current_password(user, current_password)
    set_password(store, user, new_password, keep_token=token)


def details(user: User) -> dict:
    """What a person told us about themselves, to show back to them only."""
    return {field: getattr(user, field)
            for field in ("username", "account_type", "name", "gender", "age", "phone", "email")}


ACCOUNT_WORDS = {"tourist": "tourist", "guide": "local guide", "driver": "driver"}


def own_blanks(user: User) -> dict[str, str]:
    """The words that can fill a blank like {age} in a reply to this person. Empty means not added."""
    name = user.name.title() if user.name.islower() else user.name
    return {"first_name": (name.split() or [user.username])[0], "name": name, "username": user.username,
            "account_type": ACCOUNT_WORDS.get(user.account_type, "tourist"), "age": str(user.age or ""),
            "gender": user.gender.lower(), "phone": user.phone, "email": user.email}


def update_details(store: Store, user: User, name: str, gender: str, age: int, phone: str, email: str) -> dict:
    kind = user.account_type if user.account_type in ACCOUNT_TYPES else "tourist"
    user.sqlmodel_update(_good_details(kind, name, gender, age, phone, email))
    return details(store.save(user))


def forgot_password(store: Store, username: str) -> None:
    """Leaves a note for the admin. Says nothing about whether the account exists."""
    user = store.one(User, username=username.strip().lower())
    if user and user.role != "admin":
        user.wants_reset = True
        store.save(user)


def logout(store: Store, token: str) -> None:
    if row := store.get(AuthToken, token):
        store.delete(row)


def user_for_token(store: Store, token: str) -> User | None:
    row = store.get(AuthToken, token)
    if not row or not row.expires_at or row.expires_at <= datetime.now():
        return None
    return store.get(User, row.user_id)


# ---- checks used in more than one place -----------------------------------

RATES = {Guide: (200, 50_000), Vehicle: (500, 100_000)}  # lowest and highest day rate in rupees


def _good_phone(phone: str) -> str:
    phone = phone.strip()
    if sum(c.isdigit() for c in phone) < 10 or len(phone) > 20 or any(c not in "+0123456789 -" for c in phone):
        raise ServiceError("Add a phone number with at least 10 digits.")
    return phone


def _good_rate(model: type, rate: int) -> int:
    low, high = RATES[model]
    if not low <= rate <= high:
        raise ServiceError(f"Daily rate must be between {low:,} and {high:,} rupees.")
    return rate


# ---- search ---------------------------------------------------------------

def require_area(name: str) -> str:
    area = knowledge.find_area(name)
    if not area:
        raise ServiceError(f"I don't know a town or village called '{name}' in Uttarakhand.", 404)
    return area


def _accepted_with(store: Store, viewer: User | None, column: str) -> set[int]:
    """The guides (or vehicles) that have accepted this person, whose phone they may see."""
    if not viewer:
        return set()
    return {getattr(b, column) for b in store.find(Booking, user_id=viewer.id, status=TAKEN_UP)}


def _busy(store: Store, day: date | None, column: str) -> set[int]:
    """The guides (or vehicles) already asked for on that day."""
    if not day:
        return set()
    return {getattr(b, column) for b in store.find(Booking, travel_date=day, status=ACTIVE)}


def guide_view(guide: Guide, accepted: set[int]) -> dict:
    """Public guide card. The phone number is shown only after the guide accepts a booking."""
    result = guide.model_dump(exclude={"phone", "user_id", "removed", "available"})
    if guide.id in accepted:
        result["phone"] = guide.phone
    return result


def guide_is_free(store: Store, guide_id: int, day: date) -> bool:
    return not store.find(Booking, guide_id=guide_id, travel_date=day, status=ACTIVE)


def search_guides(store: Store, city: str, day: date | None = None, language: str = "",
                  speciality: str = "", viewer: User | None = None) -> list[dict]:
    """Approved guides in a town, or every approved guide when no town is given."""
    where = dict(verified=True, removed=False, available=True)
    if city.strip():
        where["city"] = require_area(city)
    guides = store.find(Guide, sort=("-rating", "id"), **where)
    accepted, busy = _accepted_with(store, viewer, "guide_id"), _busy(store, day, "guide_id")
    return [
        guide_view(g, accepted) for g in guides
        if language.lower() in g.languages.lower()
        and speciality.lower() in g.specialities.lower()
        and g.id not in busy
    ]


def vehicle_view(vehicle: Vehicle, accepted: set[int]) -> dict:
    """Public card. Phone and number plate are shown only after the owner accepts a request."""
    result = vehicle.model_dump(exclude={"phone", "number_plate", "user_id", "removed", "available"})
    if vehicle.id in accepted:
        result |= {"phone": vehicle.phone, "number_plate": vehicle.number_plate}
    return result


def vehicle_is_free(store: Store, vehicle_id: int, day: date) -> bool:
    return not store.find(Booking, vehicle_id=vehicle_id, travel_date=day, status=ACTIVE)


def search_vehicles(store: Store, city: str, day: date | None = None, travellers: int = 1,
                    viewer: User | None = None) -> list[dict]:
    """Approved vehicles in a town, or every approved vehicle when no town is given."""
    where = dict(verified=True, removed=False, available=True)
    if city.strip():
        where["city"] = require_area(city)
    vehicles = store.find(Vehicle, sort=("rate_per_day_inr", "id"), **where)
    accepted, busy = _accepted_with(store, viewer, "vehicle_id"), _busy(store, day, "vehicle_id")
    return [vehicle_view(v, accepted) for v in vehicles if v.seats >= travellers and v.id not in busy]


# ---- bookings -------------------------------------------------------------

def quote(store: Store, option_id: str, travel_date: date | None = None, travellers: int = 1,
          pickup: str = "", drop: str = "") -> dict:
    """Price a booking from server data only. option_id is G:<guide id> or V:<vehicle id>."""
    kind, _, number = option_id.partition(":")
    if kind not in ("G", "V") or not number.isdigit():
        raise ServiceError("Only registered local guides and vehicles can be booked here.")
    if not travel_date:
        raise ServiceError("Choose a date.")
    if travel_date < date.today():
        raise ServiceError("The date is in the past.")
    partner = store.get(Guide if kind == "G" else Vehicle, int(number))
    if not partner or not partner.verified:
        raise ServiceError("That listing is not available.", 404)
    if not partner.available:
        raise ServiceError("They are not taking new requests right now.", 409)
    most = MAX_TRAVELLERS if kind == "G" else partner.seats
    if not 1 <= travellers <= most:
        raise ServiceError(f"Travellers must be between 1 and {most}.")
    common = dict(travel_date=travel_date, travellers=travellers, amount=partner.rate_per_day_inr)
    if kind == "G":
        if not guide_is_free(store, partner.id, travel_date):
            raise ServiceError("That guide is already booked on this date.", 409)
        return common | dict(kind="guide", guide_id=partner.id, vehicle_id=None, details="",
                             title=f"Guide {partner.name} in {partner.city}")
    if not pickup.strip() or not drop.strip():
        raise ServiceError("Say where to be picked up and where you are going.")
    if not vehicle_is_free(store, partner.id, travel_date):
        raise ServiceError("That vehicle is already booked on this date.", 409)
    return common | dict(kind="vehicle", guide_id=None, vehicle_id=partner.id,
                         details=f"From {pickup.strip()[:80]} to {drop.strip()[:80]}",
                         title=f"{partner.vehicle_type} with {partner.owner_name}, {partner.city}")


def set_phone(store: Store, user: User, phone: str) -> None:
    """The traveller's number, so the guide or driver can call once they accept."""
    user.phone = _good_phone(phone)
    store.save(user)


def create_booking(store: Store, user: User, option_id: str, travel_date: date | None = None,
                   travellers: int = 1, pickup: str = "", drop: str = "", phone: str = "") -> Booking:
    """Send a request to the partner. Money is paid to them directly, never through the app."""
    details = quote(store, option_id, travel_date, travellers, pickup, drop)
    if _partner(store, Booking(**details)).user_id == user.id:
        raise ServiceError("This is your own listing, so you cannot book it.")
    if phone.strip():
        set_phone(store, user, phone)
    if not user.phone:
        raise ServiceError("Add your phone number so they can call you.")
    return store.save(Booking(user_id=user.id, reference=f"PMY-{secrets.token_hex(3).upper()}", **details))


def my_booking(store: Store, user: User, booking_id: int) -> Booking:
    booking = store.get(Booking, booking_id)
    if not booking or booking.user_id != user.id:
        raise ServiceError("Booking not found.", 404)
    return booking


def list_bookings(store: Store, user: User) -> list[dict]:
    rows = store.find(Booking, sort=("-id",), user_id=user.id)
    stars = {r.booking_id: r.stars for r in store.find(Review, booking_id=[b.id for b in rows])}
    result = []
    for booking in rows:
        item = booking.model_dump(mode="json", exclude={"user_id"})
        item["stars"] = stars.get(booking.id)
        if booking.status in TAKEN_UP:
            partner = _partner(store, booking)
            item["partner_phone"] = partner.phone
            if booking.vehicle_id:
                item["number_plate"] = partner.number_plate
        result.append(item)
    return result


def _partner(store: Store, booking: Booking) -> Guide | Vehicle:
    if booking.vehicle_id:
        return store.get(Vehicle, booking.vehicle_id)
    return store.get(Guide, booking.guide_id)


def cancel_booking(store: Store, user: User, booking_id: int) -> Booking:
    booking = my_booking(store, user, booking_id)
    if booking.status not in ACTIVE:
        raise ServiceError("This booking can no longer be cancelled.")
    if booking.travel_date < date.today():
        raise ServiceError("The date has passed, so there is nothing to cancel.")
    booking.status = "cancelled"
    return store.save(booking)


def add_review(store: Store, user: User, booking_id: int, stars: int, text: str = "") -> None:
    booking = my_booking(store, user, booking_id)
    if booking.status != "accepted":
        raise ServiceError("You can leave a review after your request is accepted.")
    if booking.travel_date > date.today():
        raise ServiceError("You can leave a review from the day of your trip.")
    if not 1 <= stars <= 5:
        raise ServiceError("Stars must be 1 to 5.")
    try:
        store.save(Review(booking_id=booking.id, stars=stars, text=text[:500]))
    except Duplicate:
        raise ServiceError("You have already reviewed this.", 409) from None
    booking.status = "completed"
    booking = store.save(booking)
    column = "vehicle_id" if booking.vehicle_id else "guide_id"
    same = store.find(Booking, **{column: getattr(booking, column)})
    reviews = [r.stars for r in store.find(Review, booking_id=[b.id for b in same])]
    partner = _partner(store, booking)
    partner.rating = round(sum(reviews) / len(reviews), 1)
    store.save(partner)


# ---- partner marketplace --------------------------------------------------

def register_guide(store: Store, user: User, name: str, city: str, languages: str,
                   specialities: str, rate_per_day_inr: int, bio: str, phone: str) -> Guide:
    old = store.one(Guide, user_id=user.id)
    if old and not old.removed:
        raise ServiceError("You already have a guide profile.", 409)
    if not name.strip() or not languages.strip() or not specialities.strip():
        raise ServiceError("Name, languages and specialities are required.")
    phone = _good_phone(phone)
    _good_rate(Guide, rate_per_day_inr)
    guide = Guide(user_id=user.id, name=name.strip(), city=require_area(city), languages=languages,
                  specialities=specialities, rate_per_day_inr=rate_per_day_inr, bio=bio[:500], phone=phone)
    if old:  # applying again after being removed: same record, back to waiting for approval
        guide.id, guide.rating = old.id, old.rating
    guide = store.save(guide)
    if user.role == "tourist":
        user.role = "guide"
        store.save(user)
    return guide


def my_listings(store: Store, user: User) -> dict:
    """What this person has registered, so the form can be replaced by its status."""
    guide = store.one(Guide, user_id=user.id, removed=False)
    vehicles = store.find(Vehicle, sort=("id",), user_id=user.id, removed=False)
    shown = {"id", "city", "verified", "available", "rate_per_day_inr", "phone"}
    return {"guide": guide and guide.model_dump(include=shown | {"name"}),
            "vehicles": [v.model_dump(include=shown | {"vehicle_type", "number_plate"}) for v in vehicles]}


def update_listing(store: Store, user: User, model: type, listing_id: int, rate_per_day_inr: int | None = None,
                   phone: str | None = None, available: bool | None = None) -> None:
    """The owner changes their own price, phone or availability. Requests already sent keep their price."""
    partner = store.get(model, listing_id)
    if not partner or partner.removed or partner.user_id != user.id:
        raise ServiceError("Listing not found.", 404)
    if rate_per_day_inr is not None:
        partner.rate_per_day_inr = _good_rate(model, rate_per_day_inr)
    if phone is not None:
        partner.phone = _good_phone(phone)
    if available is not None:
        partner.available = available
    store.save(partner)


def register_vehicle(store: Store, user: User, owner_name: str, vehicle_type: str, number_plate: str,
                     seats: int, city: str, routes: str, rate_per_day_inr: int, phone: str) -> Vehicle:
    plate = "".join(number_plate.upper().split())
    if not owner_name.strip() or len(plate) < 6:
        raise ServiceError("Your name and the vehicle number are required.")
    if vehicle_type not in VEHICLE_TYPES:
        raise ServiceError(f"Vehicle type must be one of: {', '.join(VEHICLE_TYPES)}.")
    if not 1 <= seats <= 30:
        raise ServiceError("Passenger seats must be between 1 and 30.")
    phone = _good_phone(phone)
    _good_rate(Vehicle, rate_per_day_inr)
    old = store.one(Vehicle, number_plate=plate)
    if old and not (old.removed and old.user_id == user.id):
        raise ServiceError("That vehicle is already listed.", 409)
    vehicle = Vehicle(user_id=user.id, owner_name=owner_name.strip(), vehicle_type=vehicle_type,
                      number_plate=plate, seats=seats, city=require_area(city), routes=routes[:200],
                      rate_per_day_inr=rate_per_day_inr, phone=phone)
    if old:
        vehicle.id, vehicle.rating = old.id, old.rating
    try:
        vehicle = store.save(vehicle)
    except Duplicate:
        raise ServiceError("That vehicle is already listed.", 409) from None
    if user.role == "tourist":
        user.role = "guide"  # the role that opens the partner portal
        store.save(user)
    return vehicle


def _owns(store: Store, user: User, booking: Booking | None) -> bool:
    return bool(booking) and _partner(store, booking).user_id == user.id


def partner_requests(store: Store, user: User) -> list[dict]:
    """Requests for any guide profile or vehicle this person owns."""
    guides = [g.id for g in store.find(Guide, user_id=user.id)]
    vehicles = [v.id for v in store.find(Vehicle, user_id=user.id)]
    rows = (store.find(Booking, guide_id=guides) if guides else []) + (
        store.find(Booking, vehicle_id=vehicles) if vehicles else [])
    people = {p.id: p for p in store.find(User, id=[b.user_id for b in rows])}
    return [b.model_dump(mode="json", exclude={"user_id"}) | {"tourist": people[b.user_id].username}
            | ({"phone": people[b.user_id].phone} if b.status in TAKEN_UP else {})
            for b in sorted(rows, key=lambda b: b.id, reverse=True)]


def respond_to_request(store: Store, user: User, booking_id: int, accept: bool) -> Booking:
    booking = store.get(Booking, booking_id)
    if not _owns(store, user, booking):
        raise ServiceError("Request not found.", 404)
    if booking.status != "requested":
        raise ServiceError("This request was already handled.")
    if accept and booking.travel_date < date.today():
        raise ServiceError("The date of this request has passed.")
    booking.status = "accepted" if accept else "declined"
    return store.save(booking)


def _admin(user: User) -> None:
    if user.role != "admin":
        raise ServiceError("Admins only.", 403)


def admin_listings(store: Store, user: User, model: type, verified: bool = False) -> list[dict]:
    """Listings waiting for approval, or with verified=True the ones travellers can see."""
    _admin(user)
    return [row.model_dump() for row in store.find(model, sort=("city", "id"), verified=verified, removed=False)]


def _listing(store: Store, user: User, model: type, partner_id: int) -> Guide | Vehicle:
    _admin(user)
    partner = store.get(model, partner_id)
    if not partner or partner.removed:
        raise ServiceError("Listing not found.", 404)
    return partner


def verify_partner(store: Store, user: User, model: type, partner_id: int) -> None:
    partner = _listing(store, user, model, partner_id)
    partner.verified = True
    store.save(partner)


def remove_partner(store: Store, user: User, model: type, partner_id: int) -> None:
    """Reject a new listing or take down an approved one.

    A listing nobody has booked is deleted. One with bookings is only hidden, so travellers keep
    their history, and its upcoming requests are cancelled.
    """
    partner = _listing(store, user, model, partner_id)
    bookings = store.find(Booking, **{"guide_id" if model is Guide else "vehicle_id": partner.id})
    if not bookings:
        store.delete(partner)
        return
    partner.verified, partner.removed = False, True
    store.save(partner)
    for booking in bookings:
        if booking.status in ACTIVE and booking.travel_date >= date.today():
            booking.status = "cancelled"
            store.save(booking)


# ---- admin ----------------------------------------------------------------

def admin_stats(store: Store, user: User) -> dict:
    """The numbers and short lists the admin's dashboard draws."""
    _admin(user)
    people = {p.id: p for p in store.find(User)}
    guides = store.find(Guide, removed=False)
    vehicles = store.find(Vehicle, removed=False)
    bookings = store.find(Booking, sort=("-id",))
    statuses = {}
    for booking in bookings:
        late = booking.status == "requested" and booking.travel_date < date.today()
        name = "expired" if late else booking.status
        statuses[name] = statuses.get(name, 0) + 1
    towns = {}
    for kind, rows in (("Guides", guides), ("Drivers", vehicles)):
        for row in rows:
            if row.verified:
                towns.setdefault(row.city, {"Guides": 0, "Drivers": 0})[kind] += 1
    kinds = {}
    for person in people.values():
        works = person.role == "guide" or person.account_type != "tourist"
        kind = "Admins" if person.role == "admin" else "Guides and drivers" if works else "Tourists"
        kinds[kind] = kinds.get(kind, 0) + 1
    return {"waiting": sum(not row.verified for row in guides + vehicles),
            "reset_requests": sum(p.wants_reset for p in people.values()),
            "accounts": len(people),
            "tourists": kinds.get("Tourists", 0),
            "guides": sum(g.verified for g in guides),
            "vehicles": sum(v.verified for v in vehicles),
            "paused": sum(row.verified and not row.available for row in guides + vehicles),
            "bookings": statuses, "towns": towns, "people": kinds,
            "latest": [{"title": b.title, "status": b.status, "travel_date": b.travel_date.isoformat(),
                        "tourist": people[b.user_id].username} for b in bookings[:5]],
            "database": store.name}


def admin_bookings(store: Store, user: User) -> list[dict]:
    """Every request with both phone numbers. Unanswered upcoming ones come first."""
    _admin(user)
    people = {p.id: p for p in store.find(User)}
    guides = {g.id: g for g in store.find(Guide)}
    vehicles = {v.id: v for v in store.find(Vehicle)}
    result = []
    for booking in store.find(Booking, sort=("-id",)):
        traveller = people[booking.user_id]
        partner = vehicles.get(booking.vehicle_id) if booking.vehicle_id else guides.get(booking.guide_id)
        result.append(booking.model_dump(mode="json", exclude={"user_id"}) | {
            "tourist": traveller.username, "phone": traveller.phone, "partner_phone": partner.phone if partner else ""})
    today = date.today().isoformat()
    return sorted(result, key=lambda b: not (b["status"] == "requested" and b["travel_date"] >= today))


def admin_users(store: Store, user: User) -> list[dict]:
    """Every account, password requests first. Never the password or its hash."""
    _admin(user)
    people = store.find(User, sort=("-wants_reset", "username"))
    return [details(p) | {"id": p.id, "role": p.role, "wants_reset": p.wants_reset} for p in people]


def admin_reset_password(store: Store, user: User, person_id: int) -> dict:
    """A temporary password, returned once. The admin checks who is asking before pressing this."""
    _admin(user)
    person = store.get(User, person_id)
    if not person:
        raise ServiceError("No such account.", 404)
    if person.role == "admin":
        raise ServiceError("An admin password can only be reset from the computer that runs the app.", 403)
    temporary = secrets.token_urlsafe(9)
    set_password(store, person, temporary)
    with _attempts_lock:
        _attempts.pop(person.username, None)
    return {"username": person.username, "temporary": temporary}

