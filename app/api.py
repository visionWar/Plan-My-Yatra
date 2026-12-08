"""Phase 4: the FastAPI backend. Run: uvicorn app.api:app --port 8000 (docs at /docs)."""

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError

from . import agent, config, db, features, knowledge, live, services, storage, tools
from .llm import Gemini, LLMError
from .storage import Store, get_store

llm = Gemini()


@asynccontextmanager
async def lifespan(_: FastAPI):
    storage.init()
    yield


app = FastAPI(title="Plan My Yatra API", lifespan=lifespan)


@app.exception_handler(services.ServiceError)
def on_service_error(_: Request, error: services.ServiceError):
    return JSONResponse({"detail": str(error)}, status_code=error.status)


@app.exception_handler(PyMongoError)
def on_database_error(_: Request, error: PyMongoError):
    # Never pass the message on: it can contain the database address.
    return JSONResponse({"detail": "The database is not reachable. Please try again."}, status_code=503)


@app.exception_handler(LLMError)
def on_llm_error(_: Request, error: LLMError):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.exception_handler(live.LiveError)
def on_live_error(_: Request, error: live.LiveError):
    return JSONResponse({"detail": str(error)}, status_code=error.status)


def get_llm():
    return llm


def optional_user(authorization: str = Header(""), store: Store = Depends(get_store)):
    return services.user_for_token(store, authorization.removeprefix("Bearer ").strip())


def current_user(user=Depends(optional_user)):
    if not user:
        raise HTTPException(401, "Please sign in first.")
    return user


_calls: dict[str, deque] = defaultdict(deque)  # key -> times; kept in memory, so a restart clears it


def visitor(request: Request) -> str:
    """Who is asking. Our web app runs beside the API and passes the visitor's address on;
    that header is believed only from this machine."""
    host = request.client.host if request.client else "?"
    if host in ("127.0.0.1", "::1") and (told := request.headers.get("x-visitor")):
        return told[:64]
    return host


def _full(key: str, limit: int, seconds: int) -> bool:
    now = time.monotonic()
    if len(_calls) > 2000:  # forget quiet visitors so made-up addresses cannot fill the memory
        for quiet in [k for k, times in _calls.items() if not times or now - times[-1] > 3600]:
            del _calls[quiet]
    window = _calls[key]
    while window and now - window[0] > seconds:
        window.popleft()
    return len(window) >= limit


def rate_limit(request: Request, user=Depends(optional_user)):
    """Keeps one person, or a crowd of guests, from using up the Gemini quota."""
    limits = [(f"user:{user.id}" if user else f"ip:{visitor(request)}", config.LLM_CALLS_PER_MINUTE)]
    if not user:
        limits.append(("guests", config.GUEST_CALLS_PER_MINUTE))
    if any(_full(key, limit, 60) for key, limit in limits):
        raise HTTPException(429, "Too many requests. Please wait a minute.")
    for key, _ in limits:
        _calls[key].append(time.monotonic())


class Credentials(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=100)


class Details(BaseModel):
    name: str = Field(max_length=80)
    gender: str = Field(max_length=20)
    age: int
    phone: str = Field(max_length=20)
    email: str = Field(max_length=120)


class Registration(Credentials, Details):
    account_type: str = Field("tourist", max_length=10)


class ForgotIn(BaseModel):
    username: str = Field(max_length=40)


class UsernameIn(BaseModel):
    current_password: str = Field(max_length=100)
    new_username: str = Field(max_length=40)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=100)
    new_password: str = Field(max_length=100)


class ChatIn(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    message: str = Field(min_length=1, max_length=4000)


class ConfirmIn(BaseModel):
    session_id: str
    approve: bool
    phone: str = Field("", max_length=20)


class PhoneIn(BaseModel):
    phone: str = Field(max_length=20)


class ListingIn(BaseModel):
    rate_per_day_inr: int | None = None
    phone: str | None = Field(None, max_length=20)
    available: bool | None = None


class BookingIn(BaseModel):
    option_id: str
    travel_date: date | None = None
    travellers: int = 1
    pickup: str = Field("", max_length=80)
    drop: str = Field("", max_length=80)
    phone: str = Field("", max_length=20)


class VehicleIn(BaseModel):
    owner_name: str
    vehicle_type: str
    number_plate: str
    seats: int
    city: str
    routes: str = ""
    rate_per_day_inr: int
    phone: str


class ReviewIn(BaseModel):
    stars: int
    text: str = ""


class GuideIn(BaseModel):
    name: str
    city: str
    languages: str
    specialities: str
    rate_per_day_inr: int
    bio: str = ""
    phone: str = ""


class ItineraryIn(BaseModel):
    destination: str = Field(min_length=2, max_length=60)
    origin: str = Field(min_length=2, max_length=60)
    days: int = Field(ge=1, le=14)
    travellers: int = Field(ge=1, le=config.MAX_TRAVELLERS)
    budget: int = Field(gt=0)
    interests: str = Field("", max_length=200)


class PackingIn(BaseModel):
    destination: str = Field(min_length=2, max_length=60)
    month: str = Field(max_length=20)
    days: int = Field(ge=1, le=30)
    activities: str = Field("", max_length=200)


class ExtractIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)


@app.get("/health")
def health():
    return {"status": "ok", "model": config.MODEL, "maps": live.maps_ready(), "database": storage.current()}


@app.get("/areas")
def areas():
    return knowledge.area_names()


@app.get("/districts")
def districts():
    return knowledge.districts()


@app.get("/places")
def places(query: str = "", category: str = "", district: str = "", limit: int = 12):
    return [knowledge.card(p) for p in knowledge.search_places(query, category, district, min(max(limit, 1), 50))]


@app.get("/search")
def search(query: str = Query(max_length=500), category: str = ""):
    """What the search boxes show: named matches only, empty when there are none."""
    pages, villages_found = knowledge.lookup(query, category)
    return {"places": [knowledge.card(p) for p in pages], "villages": villages_found}


@app.get("/gallery")
def gallery(name: list[str] = Query(default=[], max_length=24)):
    """Cards for exactly these pages, used for the photo banners and rows."""
    return [knowledge.card(p, 200) for p in map(knowledge.find_place, name) if p]


@app.get("/villages")
def villages(name: str = "", district: str = "", limit: int = 100):
    return knowledge.search_villages(name, district, min(max(limit, 1), 500))


@app.get("/links")
def links():
    return {"links": knowledge.official_links(), "season": knowledge.official().get("season")}


@app.get("/weather")
def weather(name: str, district: str = ""):
    return live.weather(name, district)


@app.get("/stays", dependencies=[Depends(rate_limit)])
def stays(name: str, district: str = ""):
    return live.nearby_stays(name, district)


@app.get("/route", dependencies=[Depends(rate_limit)])
def route(origin: str, destination: str):
    return live.road_route(origin, destination)


# ---- accounts -------------------------------------------------------------

def _login(store: Store, username: str, password: str):
    token, user = services.login(store, username, password)
    return {"token": token, "username": user.username, "role": user.role, "phone": user.phone,
            "name": user.name, "account_type": user.account_type}


@app.post("/auth/register")
def register(body: Registration, request: Request, store: Store = Depends(get_store)):
    mine = f"signup:{visitor(request)}"
    if _full(mine, config.SIGNUPS_PER_HOUR, 3600) or _full("signups", config.SIGNUPS_PER_HOUR_ALL, 3600):
        raise HTTPException(429, "Too many new accounts just now. Please try again in an hour.")
    services.register(store, body.username, body.password, body.model_dump(exclude={"username", "password"}))
    for key in (mine, "signups"):  # only accounts really made are counted, not mistakes in the form
        _calls[key].append(time.monotonic())
    return _login(store, body.username, body.password)


@app.post("/auth/login")
def login(body: Credentials, store: Store = Depends(get_store)):
    return _login(store, body.username, body.password)


@app.post("/auth/logout")
def logout(authorization: str = Header(""), store: Store = Depends(get_store)):
    services.logout(store, authorization.removeprefix("Bearer ").strip())
    return {"ok": True}


@app.post("/auth/forgot", dependencies=[Depends(rate_limit)])
def forgot(body: ForgotIn, store: Store = Depends(get_store)):
    services.forgot_password(store, body.username)
    return {"ok": True}


@app.get("/account/details")
def my_details(user=Depends(current_user)):
    return services.details(user)


@app.post("/account/details")
def change_details(body: Details, user=Depends(current_user), store: Store = Depends(get_store)):
    return services.update_details(store, user, **body.model_dump())


@app.post("/account/username")
def change_username(body: UsernameIn, user=Depends(current_user), store: Store = Depends(get_store)):
    return {"username": services.change_username(store, user, **body.model_dump()).username}


@app.post("/account/phone")
def change_phone(body: PhoneIn, user=Depends(current_user), store: Store = Depends(get_store)):
    services.set_phone(store, user, body.phone)
    return {"phone": user.phone}


@app.post("/account/password")
def change_password(body: PasswordIn, authorization: str = Header(""), user=Depends(current_user),
                    store: Store = Depends(get_store)):
    services.change_password(store, user, body.current_password, body.new_password,
                             authorization.removeprefix("Bearer ").strip())
    return {"ok": True}


# ---- bookings -------------------------------------------------------------

@app.post("/quote")
def quote(body: BookingIn, store: Store = Depends(get_store)):
    return services.quote(store, **body.model_dump(exclude={"phone"}))


@app.post("/bookings")
def book(body: BookingIn, user=Depends(current_user), store: Store = Depends(get_store)):
    return services.create_booking(store, user, **body.model_dump())


@app.get("/bookings")
def bookings(user=Depends(current_user), store: Store = Depends(get_store)):
    return services.list_bookings(store, user)


@app.post("/bookings/{booking_id}/cancel")
def cancel(booking_id: int, user=Depends(current_user), store: Store = Depends(get_store)):
    return services.cancel_booking(store, user, booking_id)


@app.post("/bookings/{booking_id}/review")
def review(booking_id: int, body: ReviewIn, user=Depends(current_user), store: Store = Depends(get_store)):
    services.add_review(store, user, booking_id, body.stars, body.text)
    return {"ok": True}


# ---- guides ---------------------------------------------------------------

@app.get("/guides")
def guides(city: str, travel_date: date | None = None, language: str = "", speciality: str = "",
           user=Depends(optional_user), store: Store = Depends(get_store)):
    return services.search_guides(store, city, travel_date, language, speciality, user)


@app.post("/guides")
def become_guide(body: GuideIn, user=Depends(current_user), store: Store = Depends(get_store)):
    guide = services.register_guide(store, user, **body.model_dump())
    return {"id": guide.id, "verified": guide.verified}


@app.get("/vehicles")
def vehicles(city: str, travel_date: date | None = None, travellers: int = 1,
             user=Depends(optional_user), store: Store = Depends(get_store)):
    return services.search_vehicles(store, city, travel_date, travellers, user)


@app.post("/vehicles")
def list_vehicle(body: VehicleIn, user=Depends(current_user), store: Store = Depends(get_store)):
    vehicle = services.register_vehicle(store, user, **body.model_dump())
    return {"id": vehicle.id, "verified": vehicle.verified}


# ---- partner desk ---------------------------------------------------------

@app.get("/partner/listings")
def my_listings(user=Depends(current_user), store: Store = Depends(get_store)):
    return services.my_listings(store, user)


@app.get("/partner/requests")
def requests_for_me(user=Depends(current_user), store: Store = Depends(get_store)):
    return services.partner_requests(store, user)


@app.post("/partner/requests/{booking_id}")
def answer_request(booking_id: int, accept: bool, user=Depends(current_user), store: Store = Depends(get_store)):
    return services.respond_to_request(store, user, booking_id, accept)


LISTINGS = {"guides": db.Guide, "vehicles": db.Vehicle}


def listing(kind: str):
    if kind not in LISTINGS:
        raise HTTPException(404, "Unknown listing type.")
    return LISTINGS[kind]


@app.post("/partner/listings/{kind}/{listing_id}")
def update_listing(kind: str, listing_id: int, body: ListingIn, user=Depends(current_user),
                   store: Store = Depends(get_store)):
    services.update_listing(store, user, listing(kind), listing_id, **body.model_dump())
    return {"ok": True}


# These come before "/admin/{kind}", which would otherwise take them for a kind of listing.
@app.get("/admin/stats")
def admin_stats(user=Depends(current_user), store: Store = Depends(get_store)):
    return services.admin_stats(store, user)


@app.get("/admin/bookings")
def admin_bookings(user=Depends(current_user), store: Store = Depends(get_store)):
    return services.admin_bookings(store, user)


@app.get("/admin/users")
def admin_users(user=Depends(current_user), store: Store = Depends(get_store)):
    return services.admin_users(store, user)


@app.post("/admin/users/{person_id}/reset")
def admin_reset(person_id: int, user=Depends(current_user), store: Store = Depends(get_store)):
    return services.admin_reset_password(store, user, person_id)


@app.get("/admin/{kind}")
def admin_listings(kind: str, verified: bool = False, user=Depends(current_user),
                   store: Store = Depends(get_store)):
    return services.admin_listings(store, user, listing(kind), verified)


@app.post("/admin/{kind}/{partner_id}/verify")
def verify(kind: str, partner_id: int, user=Depends(current_user), store: Store = Depends(get_store)):
    services.verify_partner(store, user, listing(kind), partner_id)
    return {"ok": True}


@app.post("/admin/{kind}/{partner_id}/remove")
def remove(kind: str, partner_id: int, user=Depends(current_user), store: Store = Depends(get_store)):
    services.remove_partner(store, user, listing(kind), partner_id)
    return {"ok": True}


# ---- LLM features ---------------------------------------------------------

@app.post("/chat", dependencies=[Depends(rate_limit)])
def chat(body: ChatIn, user=Depends(optional_user), store: Store = Depends(get_store), model=Depends(get_llm)):
    return agent.chat(tools.Context(store, body.session_id, user), body.message, model)


@app.post("/chat/confirm")
def confirm(body: ConfirmIn, user=Depends(current_user), store: Store = Depends(get_store)):
    ctx = tools.Context(store, body.session_id, user)
    if body.approve and body.phone.strip():
        services.set_phone(store, user, body.phone)
    reply = agent.resolve_pending(ctx, body.approve)
    agent.save_turn(ctx, "Yes, confirm" if body.approve else "No, don't", reply, [])
    waiting = agent.pending(ctx)  # still there if something was missing
    return {"reply": reply, "pending": waiting.summary if waiting else None}


@app.post("/plan/itinerary", dependencies=[Depends(rate_limit)])
def plan_itinerary(body: ItineraryIn, model=Depends(get_llm)):
    return {"text": features.itinerary(model, **body.model_dump())}


@app.post("/plan/packing", dependencies=[Depends(rate_limit)])
def plan_packing(body: PackingIn, model=Depends(get_llm)):
    return {"text": features.packing_list(model, **body.model_dump())}


@app.post("/extract", dependencies=[Depends(rate_limit)])
def extract(body: ExtractIn, model=Depends(get_llm)):
    return features.extract_trip(model, body.text)
