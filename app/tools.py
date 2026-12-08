"""Phase 5: the agent's tools. The model chooses a tool; only this code touches data."""

import json
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import knowledge, live, services
from .config import MAX_TRAVELLERS
from .db import PendingAction, User
from .guardrails import clean_tool_data
from .storage import Store


@dataclass
class Context:
    store: Store
    session_id: str
    user: User | None = None


class SearchKnowledge(BaseModel):
    query: str = Field(description="English spelling of the place, temple, trek or topic")
    category: Literal["", "char-dham", "panch-kedar", "panch-badri", "temple", "prayag", "town",
                      "nature", "culture"] = ""
    district: str = Field("", description="only if the user named a district")


class FindVillage(BaseModel):
    name: str = Field(description="village name in English spelling, may be partial")
    district: str = ""


class OfficialLinks(BaseModel):
    topic: Literal["", "registration", "helicopter", "bus", "train", "stay", "tourism"] = ""


class PlaceSpot(BaseModel):
    place: str = Field(description="town, village or temple in Uttarakhand, English spelling")
    district: str = Field("", description="only if the user named it or the name is shared")


class RoadRoute(BaseModel):
    origin: str = Field(description="starting point; may be outside Uttarakhand, for example Delhi")
    destination: str


class SearchGuides(BaseModel):
    city: str = Field("", description="town or village in Uttarakhand; leave empty to list every registered guide")
    travel_date: date | None = None
    language: str = ""
    speciality: str = Field("", description="for example pilgrimage, trekking, birding")


class ProposeBooking(BaseModel):
    guide_id: int = Field(description="id from search_guides")
    travel_date: date = Field(description="YYYY-MM-DD")
    travellers: int = Field(1, ge=1, le=MAX_TRAVELLERS)


class SearchVehicles(BaseModel):
    city: str = Field("", description="town or village where the ride starts; leave empty to list every registered vehicle")
    travel_date: date | None = None
    travellers: int = Field(1, ge=1, le=30)


class ProposeRide(BaseModel):
    vehicle_id: int = Field(description="id from search_vehicles")
    travel_date: date = Field(description="YYYY-MM-DD")
    pickup: str = Field(description="where to pick up, as the user said it")
    drop: str = Field(description="where they are going, as the user said it")
    travellers: int = Field(1, ge=1, le=30)


class ShowMyDetails(BaseModel):
    pass


class ListBookings(BaseModel):
    pass


class ProposeCancellation(BaseModel):
    booking_id: int


LOCATION_ONLY = ("All that is known is each place's name, kind, district and map link (OpenStreetMap). Tell them "
                 "that in your own friendly words, with the link, and say you don't know more. Do not add anything "
                 "about scenery, treks, temples, history, seasons or how to get there.")


def _only_located(query: str, villages: list[dict]) -> list[dict]:
    """The villages the query names exactly, when we have no article about that name."""
    name = " ".join(w for w in query.lower().split() if w not in ("village", "gaon", "hamlet"))
    if knowledge.find_place(query):
        return []
    return [v for v in villages if v["name"].lower() == name]


def _search_knowledge(ctx: Context, args: SearchKnowledge):
    found = knowledge.search_places(args.query, args.category, args.district, limit=8 if args.category else 3)
    length = 600 if args.category else 2500
    cards = [{k: v for k, v in knowledge.card(p, length).items() if k != "photo"} for p in found]
    result = {"results": cards, "source": "Wikipedia"}
    # A name with no article of its own may still be a village we can locate.
    if not knowledge.find_place(args.query) and (villages := knowledge.search_villages(args.query, args.district, limit=5)):
        result["villages"] = villages
        result["note"] = ("These villages are known by name, district and map position only (OpenStreetMap). "
                          "Say where they are and that you have no description of them.")
        if only := _only_located(args.query, villages):
            result.update(results=[], villages=only, only_location=True, source="OpenStreetMap",
                          note=LOCATION_ONLY)
    elif not found:
        result["note"] = "Nothing about this in the knowledge base. Say you don't have it."
    return result


def _find_village(ctx: Context, args: FindVillage):
    found = knowledge.search_villages(args.name, args.district, limit=10)
    only = _only_located(args.name, found)
    return {"villages": only or found, "source": "OpenStreetMap", "only_location": bool(only),
            "note": LOCATION_ONLY if only else
                    "Only name, district and map position are known for villages. Do not describe them further."}


def _official_links(ctx: Context, args: OfficialLinks):
    return {"links": knowledge.official_links(args.topic), "season": knowledge.official().get("season")}


def _get_weather(ctx: Context, args: PlaceSpot):
    return live.weather(args.place, args.district)


def _nearby_stays(ctx: Context, args: PlaceSpot):
    return live.nearby_stays(args.place, args.district)


def _road_route(ctx: Context, args: RoadRoute):
    return live.road_route(args.origin, args.destination)


def _listed(kind: str, city: str, search) -> dict:
    """Search the town first, then everywhere, and tell the model whether any Book button will show."""
    found = search(city)
    if found:
        return {kind: found}
    if city.strip() and (found := search("")):
        return {kind: found, "elsewhere": True,
                "note": f"No {kind[:-1]} is registered in {city}. These are from other towns: say so, with each town."}
    return {kind: [], "note": f"No {kind[:-1]} is available in ANY town for this request, so there is NO Book button "
                              "under your reply. Say none is available right now. Do not offer to look in another "
                              "town and do not mention booking buttons."}


def _search_guides(ctx: Context, args: SearchGuides):
    return _listed("guides", args.city, lambda city: services.search_guides(
        ctx.store, city, args.travel_date, args.language, args.speciality, ctx.user))


def _set_pending(ctx: Context, action: str, payload: dict, summary: str):
    ctx.store.save(PendingAction(session_id=ctx.session_id, user_id=ctx.user.id, action=action,
                                    payload_json=json.dumps(payload), summary=summary))
    return {"status": "waiting_for_user_confirmation", "summary": summary}


def _propose_booking(ctx: Context, args: ProposeBooking):
    if not ctx.user:
        return {"error": "The user must sign in before booking."}
    payload = {"option_id": f"G:{args.guide_id}", "travel_date": args.travel_date.isoformat(),
               "travellers": args.travellers}
    details = services.quote(ctx.store, payload["option_id"], args.travel_date, args.travellers)
    summary = (f"{details['title']} on {details['travel_date']:%d %b %Y} for {args.travellers} traveller(s): "
               f"₹{details['amount']:,} a day, paid to the guide directly")
    return _set_pending(ctx, "book", payload, summary)


def _search_vehicles(ctx: Context, args: SearchVehicles):
    return _listed("vehicles", args.city, lambda city: services.search_vehicles(
        ctx.store, city, args.travel_date, args.travellers, ctx.user))


def _propose_ride(ctx: Context, args: ProposeRide):
    if not ctx.user:
        return {"error": "The user must sign in before booking."}
    payload = {"option_id": f"V:{args.vehicle_id}", "travel_date": args.travel_date.isoformat(),
               "travellers": args.travellers, "pickup": args.pickup, "drop": args.drop}
    details = services.quote(ctx.store, payload["option_id"], args.travel_date, args.travellers, args.pickup, args.drop)
    summary = (f"{details['title']}. {details['details']} on {details['travel_date']:%d %b %Y} for "
               f"{args.travellers} traveller(s): ₹{details['amount']:,} a day, paid to the owner directly")
    return _set_pending(ctx, "book", payload, summary)


def _show_my_details(ctx: Context, args: ShowMyDetails):
    """The model gets only the names of blanks. The app writes the values into its reply afterwards."""
    if not ctx.user:
        return {"error": "The user must sign in to see their details."}
    blanks = {f"{{{field}}}": "ready" if value else "not added yet"
              for field, value in services.own_blanks(ctx.user).items()}
    return {"blanks": blanks,
            "note": "Answer as yourself, in warm sentences, in the user's language and script. Where a value "
                    "belongs, write its blank exactly as shown, e.g. 'you are {age} years old'; the app puts the "
                    "real value there. Use only the blanks that answer the question. For one marked 'not added "
                    "yet', say so instead and mention Account settings in the side panel."}


def _list_bookings(ctx: Context, args: ListBookings):
    if not ctx.user:
        return {"error": "The user must sign in to see bookings."}
    return {"bookings": services.list_bookings(ctx.store, ctx.user)[:10]}


def _propose_cancellation(ctx: Context, args: ProposeCancellation):
    if not ctx.user:
        return {"error": "The user must sign in first."}
    booking = services.my_booking(ctx.store, ctx.user, args.booking_id)
    return _set_pending(ctx, "cancel", args.model_dump(), f"Cancel {booking.reference}: {booking.title}")


TOOLS = {
    "search_knowledge": (SearchKnowledge, _search_knowledge, "Look up Uttarakhand temples, dhams, towns, treks, parks and culture."),
    "find_village": (FindVillage, _find_village, "Find a village by name: its district and location on the map."),
    "official_links": (OfficialLinks, _official_links, "Official sites for yatra registration, helicopter, bus, train and government stays."),
    "get_weather": (PlaceSpot, _get_weather, "Current weather and 7 day forecast for a place."),
    "nearby_stays": (PlaceSpot, _nearby_stays, "Hotels and homestays on the map near a place. Distances are straight-line. No ratings or prices."),
    "road_route": (RoadRoute, _road_route, "Driving distance and the minimum driving time between two places."),
    "search_guides": (SearchGuides, _search_guides, "Find approved local guides in a town or village, or all of them. The app shows each with a Book button."),
    "propose_booking": (ProposeBooking, _propose_booking, "Prepare a guide request for the user to confirm. Does not send it."),
    "search_vehicles": (SearchVehicles, _search_vehicles, "Find approved local taxis, jeeps and travellers for hire, with driver. The app shows each with a Book button."),
    "propose_ride": (ProposeRide, _propose_ride, "Prepare a vehicle request for the user to confirm. Does not send it."),
    "show_my_details": (ShowMyDetails, _show_my_details, "Answer about the signed-in user's own account details: name, age, gender, phone, email, username, account type."),
    "list_bookings": (ListBookings, _list_bookings, "Show the signed-in user's guide and vehicle requests."),
    "propose_cancellation": (ProposeCancellation, _propose_cancellation, "Prepare a cancellation for the user to confirm."),
}

DECLARATIONS = [
    {"name": name, "description": description, "parameters": schema.model_json_schema()}
    for name, (schema, _, description) in TOOLS.items()
]


def run_tool(ctx: Context, name: str, args: dict) -> dict:
    """Validate arguments, run the tool and return plain data (errors included)."""
    if name not in TOOLS:
        return {"error": f"Unknown tool {name}"}
    schema, function, _ = TOOLS[name]
    try:
        return clean_tool_data(function(ctx, schema.model_validate(args or {})))
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        return {"error": f"Invalid arguments. {problems}"}
    except (services.ServiceError, live.LiveError) as error:
        return {"error": str(error)}
