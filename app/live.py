"""Live data: weather (Open-Meteo, no key) and maps (Geoapify, your free key in .env).

Geoapify's data comes largely from OpenStreetMap and must be credited wherever it is shown.
A daily cap keeps the app inside the free plan.
"""

import os
import time
from datetime import date
from urllib.parse import urlencode

import requests

from . import knowledge

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
PLACES_URL = "https://api.geoapify.com/v2/places"
ROUTES_URL = "https://api.geoapify.com/v1/routing"
SEARCH_URL = "https://api.geoapify.com/v1/geocode/search"
CREDIT = "Powered by Geoapify, © OpenStreetMap contributors"
STAY_RADIUS_M = 10_000
WIDE_RADIUS_M = 30_000  # small villages often have nothing mapped nearby
# Words that mean one exact spot, not the town named in front of them.
LANDMARKS = ("airport", "station", "bus stand", "bus stop", "helipad")
ALSO_CALLED = {"dehradun airport": "Jolly Grant Airport"}

SKY = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Freezing fog",
       51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
       61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
       71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers",
       81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Heavy snow showers",
       95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail"}

# Big cities outside the state. Some villages in Uttarakhand share these names (there is a Jaipur).
OUTSIDE = {"delhi", "new delhi", "noida", "gurgaon", "gurugram", "ghaziabad", "faridabad", "meerut", "chandigarh",
           "ambala", "shimla", "amritsar", "jaipur", "agra", "lucknow", "bareilly", "moradabad", "saharanpur",
           "mumbai", "pune", "ahmedabad", "kolkata", "patna", "indore", "bhopal", "hyderabad", "bengaluru", "chennai"}

_weather_cache: dict[tuple, tuple[float, dict]] = {}
_used = {"day": None, "calls": 0}


class LiveError(Exception):
    """A message that is safe to show the user."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _settlement(name: str, lat: float, lon: float) -> tuple[float, float]:
    """Wikipedia points can be rough (Yamunotri's is 1 km above the temple), so a same-named
    OpenStreetMap settlement within about 5 km wins."""
    for village in knowledge.search_villages(name, limit=50):
        if village["name"].lower() == name.lower() and abs(village["lat"] - lat) < 0.05 and abs(village["lon"] - lon) < 0.05:
            return village["lat"], village["lon"]
    return lat, lon


def locate(name: str, district: str = "") -> dict:
    """Turn a place or village name into one point. Asks for the district when the name is shared."""
    place = knowledge.find_place(name)
    wanted = knowledge.short_name(place["name"] if place else name).removesuffix(" Temple")
    # A temple page may lack a position while the town page of the same name has one.
    same = [p for p in knowledge.places() if knowledge.short_name(p["name"]).removesuffix(" Temple") == wanted]
    for page in ([place] if place else []) + same:
        if page["lat"] and (not district or page["district"].lower() == district.lower()):
            lat, lon = _settlement(wanted, page["lat"], page["lon"])
            return {"name": knowledge.short_name(page["name"]), "district": page["district"], "lat": lat, "lon": lon}
    # Only a whole-name match counts, so "Patal Bhuvaneshwar" never becomes some village called Patal.
    names = [wanted]
    if not place and len(wanted.split()) > 1:
        names.append(wanted.split()[0])  # "Ghuttu Bhilang": a village followed by its valley
    for text in names:
        found = knowledge.search_villages(text, district, limit=50)
        if exact := [v for v in found if v["name"].lower() == text.lower()]:
            break
    else:
        raise LiveError(f"I can't place '{name}' on the map.", 404)
    bigger = [v for v in exact if v["kind"] != "hamlet"] or exact
    districts = sorted({v["district"] for v in bigger})
    if len(districts) > 1:
        raise LiveError(f"There is a {bigger[0]['name']} in {', '.join(districts)}. Which district?")
    return {k: bigger[0][k] for k in ("name", "district", "lat", "lon")}


def weather(name: str, district: str = "") -> dict:
    """Current conditions and a 7 day forecast. Kept for 30 minutes."""
    spot = locate(name, district)
    key = (spot["lat"], spot["lon"])
    saved = _weather_cache.get(key)
    if not saved or time.monotonic() - saved[0] > 1800:
        try:
            response = requests.get(WEATHER_URL, timeout=20, params={
                "latitude": spot["lat"], "longitude": spot["lon"], "timezone": "Asia/Kolkata", "forecast_days": 7,
                "current": "temperature_2m,weather_code",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,snowfall_sum"})
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError):
            raise LiveError("The weather service is not answering. Try again later.", 503) from None
        daily = data["daily"]
        saved = (time.monotonic(), {
            "now": {"temperature_c": data["current"]["temperature_2m"],
                    "sky": SKY.get(data["current"]["weather_code"], "Unknown")},
            "days": [{"date": day, "sky": SKY.get(daily["weather_code"][i], "Unknown"),
                      "max_c": daily["temperature_2m_max"][i], "min_c": daily["temperature_2m_min"][i],
                      "rain_chance_percent": daily["precipitation_probability_max"][i],
                      "snow_cm": daily["snowfall_sum"][i]} for i, day in enumerate(daily["time"])]})
        _weather_cache[key] = saved
    return {"place": spot["name"], "district": spot["district"], **saved[1], "source": "Open-Meteo.com",
            "source_link": "https://open-meteo.com/"}


def maps_ready() -> bool:
    return bool(os.getenv("GEOAPIFY_API_KEY"))


def _geoapify(url: str, params: dict) -> dict:
    if not maps_ready():
        raise LiveError("Maps are not set up yet. Add GEOAPIFY_API_KEY to the .env file.", 503)
    if _used["day"] != date.today():
        _used.update(day=date.today(), calls=0)
    if _used["calls"] >= int(os.getenv("GEOAPIFY_DAILY_LIMIT", "500")):
        raise LiveError("Today's map limit for this app is used up. Try tomorrow.", 429)
    _used["calls"] += 1
    # The key travels in the address, so never put the address or the error in a message or log.
    try:
        response = requests.get(url, params=params | {"apiKey": os.environ["GEOAPIFY_API_KEY"]}, timeout=20)
        if response.status_code in (401, 403):
            raise LiveError("The map service rejected the key. Check GEOAPIFY_API_KEY in .env.", 502)
        if not response.ok:
            raise LiveError(f"The map service could not do that ({response.status_code}).",
                            400 if response.status_code == 400 else 502)
        return response.json()
    except (requests.RequestException, ValueError):
        raise LiveError("The map service is not reachable right now.", 503) from None


def nearby_stays(name: str, district: str = "") -> dict:
    """Places to stay that are on the map, nearest first. Not bookable in this app.

    Looks within 10 km, then within 30 km if the map has nothing that close.
    """
    spot = locate(name, district)
    point = f"{spot['lon']},{spot['lat']}"  # Geoapify wants longitude first here
    for radius in (STAY_RADIUS_M, WIDE_RADIUS_M):
        data = _geoapify(PLACES_URL, {"categories": "accommodation", "filter": f"circle:{point},{radius}",
                                      "bias": f"proximity:{point}", "limit": 20, "lang": "en"})
        found = [f["properties"] for f in data.get("features", []) if f.get("properties", {}).get("name")]
        if found:
            break
    found.sort(key=lambda p: p.get("distance", radius))
    stays = []
    for place in found[:8]:
        website = place.get("website") or ""
        stays.append({"name": place["name"], "address": place.get("formatted", ""),
                      "km": round(place["distance"] / 1000, 1) if "distance" in place else None,
                      "phone": (place.get("contact") or {}).get("phone"),
                      "website": website if website.startswith(("http://", "https://")) else None,
                      "map": knowledge.map_link(place)})
    return {"near": spot["name"], "within_km": radius // 1000, "stays": stays,
            "distances": "straight line, the road is longer", "source": CREDIT}


def _search_point(name: str) -> tuple[str, str]:
    """For places outside our own data, like Delhi: 'lat,lon' and what was matched."""
    data = _geoapify(SEARCH_URL, {"text": f"{name}, India", "filter": "countrycode:in", "limit": 1,
                                  "format": "json", "lang": "en"})
    best = (data.get("results") or [{}])[0]
    kind = best.get("result_type")
    # A city or state with exactly this name, or else a confident match. Loose matches are often
    # a different place with one word in common.
    exact = kind in ("city", "state") and (best.get(kind) or "").lower() == name.strip().lower()
    if not best or not (exact or (best.get("rank") or {}).get("confidence", 0) >= 0.7):
        raise LiveError(f"I can't place '{name}' on the map.", 404)
    return f"{best['lat']},{best['lon']}", best.get("formatted", name)


def _route_point(name: str) -> tuple[str, str]:
    def ours(text: str) -> tuple[str, str]:
        spot = locate(text)
        return f"{spot['lat']},{spot['lon']}", f"{spot['name']}, {spot['district']}"

    key = " ".join(name.lower().split())
    if any(word in key for word in LANDMARKS):
        try:
            return _search_point(ALSO_CALLED.get(key, name))
        except LiveError as error:
            if error.status != 404 or "airport" in key:  # an airport is far from its namesake town
                raise
            return ours(name)
    if key not in OUTSIDE:
        try:
            return ours(name)
        except LiveError as error:
            if error.status != 404:
                raise
    return _search_point(name)


def road_route(origin: str, destination: str) -> dict:
    """Driving distance and time between places we know or places the map service can find."""
    (start, start_name), (end, end_name) = _route_point(origin), _route_point(destination)
    missing = LiveError(f"The map has no complete driving road from {start_name} to {end_name}. "
                        "The road may exist but be missing from the map, so ask locally.", 404)
    try:
        data = _geoapify(ROUTES_URL, {"waypoints": f"{start}|{end}", "mode": "drive", "format": "json"})
    except LiveError as error:
        raise missing if error.status == 400 else error
    if not data.get("results"):
        raise missing
    best = data["results"][0]
    return {"origin": start_name, "destination": end_name, "km": round(best["distance"] / 1000),
            "minimum_hours": round(best["time"] / 3600, 1),
            "map": "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "origin": start, "destination": end}),
            "note": "The time assumes a clear, fast road with no stops. Hill journeys often take far longer, "
                    "and mountain roads can close, so check locally.",
            "source": CREDIT}
