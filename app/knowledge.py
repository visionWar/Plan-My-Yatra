"""What the app knows about Uttarakhand, and how to look it up (the "retrieval" in RAG).

Nothing here is invented: places come from Wikipedia, villages from OpenStreetMap and the
booking links from official sites. Refresh with scripts/import_knowledge.py.
"""

import json
import math
import re
from collections import Counter
from datetime import date
from functools import lru_cache

from .config import KNOWLEDGE_DIR

# Spellings people actually type -> the name used in the data.
ALIASES = {
    "kedarnath": "Kedarnath Temple", "kedar nath": "Kedarnath Temple", "badrinath": "Badrinath Temple",
    "badri nath": "Badrinath Temple", "yamunotri": "Yamunotri Temple",
    "jyotirmath": "Joshimath", "mussorie": "Mussoorie", "hardwar": "Haridwar", "hrishikesh": "Rishikesh",
    "corbett": "Jim Corbett National Park", "jim corbett": "Jim Corbett National Park",
    "valley of flowers": "Valley of Flowers National Park", "hemkund": "Hemkund Sahib",
    "neem karoli": "Kainchi Dham", "neeb karori": "Kainchi Dham", "auli": "Auli, India", "panch badri": "Sapta Badri", "guptkashi": "Guptakashi",
    "lansdowne": "Lansdowne, India", "mana": "Mana, Uttarakhand", "chamba": "Chamba, Uttarakhand",
}
STOP = set("a an and are about at be best can do for from go how i in is it me near of on or please see "
           "tell temple temples that the there these to uttarakhand visit what when where which with you "
           "places place kya hai ke ka ki mein se batao "
           # filler people add around a name when they type a whole question
           "more some any information info detail details know want give would could will also my us am "
           "village villages town gaon gram bare baare mujhe bataye batayein jankari paas".split())


def _read(name: str) -> dict:
    path = KNOWLEDGE_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@lru_cache(maxsize=1)
def places() -> tuple[dict, ...]:
    return tuple(_read("places.json").get("places", []))


@lru_cache(maxsize=1)
def villages() -> tuple[dict, ...]:
    return tuple(_read("villages.json").get("villages", []))


@lru_cache(maxsize=1)
def official() -> dict:
    return _read("official.json")


@lru_cache(maxsize=1)
def photos() -> dict[str, dict]:
    """Place name -> picture address and credit (Wikimedia Commons)."""
    return _read("photos.json").get("places", {})


def districts() -> list[str]:
    return sorted({v["district"] for v in villages()})


def official_links(topic: str = "") -> list[dict]:
    return [link for link in official().get("links", []) if topic in ("", link["topic"])]


def short_name(name: str) -> str:
    """'Mana, Uttarakhand' -> 'Mana'."""
    return name.split(",")[0].strip()


def find_place(name: str) -> dict | None:
    key = (name or "").strip().lower()
    wanted = ALIASES.get(key, name or "").strip().lower()
    for match in (lambda n: n == wanted, lambda n: short_name(n) == wanted):
        for place in places():
            if match(place["name"].lower()):
                return place
    return None


def card(place: dict, length: int = 2500) -> dict:
    """What a tool or a page gets: the text, where it is, where it came from, and season facts."""
    result = {k: place[k] for k in ("name", "category", "district", "lat", "lon", "url")}
    result["about"] = place["text"][:length]
    result["photo"] = photos().get(place["name"])
    result["map"] = map_link(place) if place["lat"] else None
    season = official()
    for dham, note in season.get("winter_seats", {}).items():
        if place["name"] in (dham, f"{dham} Temple"):
            result["season"] = f"{season['season']} {note}"
    return result


DHAMS = {"Badrinath": r"badri ?nath|बद्रीनाथ|बदरीनाथ", "Kedarnath": r"kedar ?nath|केदारनाथ",
         "Gangotri": r"gangotri|गंगोत्री", "Yamunotri": r"yamunotri|यमुनोत्री"}
ALL_DHAMS = r"char ?-?dham|चार ?धाम"


def season_status(today: date) -> str:
    """The Char Dham dates change every year, so only the sure winter months count as closed."""
    if today.month in (12, 1, 2, 3):
        return "closed"
    return "open" if today.month in (6, 7, 8, 9) else "unsure"


def season_note(today: date) -> str:
    """One line for the model about today."""
    return {
        "closed": ("Today the Char Dham temples are closed for winter, not 'may be closed'. When the latest "
                   "message names one, the app already prints that above your reply: do not repeat it. "
                   "Still reply in the user's own language and script."),
        "open": "The Char Dham temples are normally open at this time of year.",
        "unsure": "The Char Dham opening or closing dates fall around now: tell the user to check them.",
    }[season_status(today)]


def closed_notice(text: str, today: date) -> str:
    """A fixed warning for any Char Dham named in the text during winter, or an empty string."""
    if season_status(today) != "closed":
        return ""
    text = text.lower()
    named = [dham for dham, pattern in DHAMS.items() if re.search(pattern, text)]
    if re.search(ALL_DHAMS, text) or len(named) == len(DHAMS):
        return "**The Char Dham temples are closed now for winter.** They usually reopen around April or May."
    if not named:
        return ""
    which = " and ".join([", ".join(named[:-1]), named[-1]]) if len(named) > 1 else named[0]
    seats = " ".join(official().get("winter_seats", {}).get(dham, "") for dham in named)
    plural = "s are" if len(named) > 1 else " is"
    return f"**{which} temple{plural} closed now for winter**, usually until about April or May. {seats}".strip()


def map_link(item: dict) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={item['lat']},{item['lon']}"


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1]


@lru_cache(maxsize=1)
def _index() -> tuple[list[Counter], Counter]:
    counts = [Counter(_words(p["name"] + " " + p["text"])) for p in places()]
    return counts, Counter(word for c in counts for word in c)


def search_places(query: str = "", category: str = "", district: str = "", limit: int = 4) -> list[dict]:
    """Name matches first, then pages whose text best matches the words (rare words count more)."""
    counts, spread = _index()
    words = _words(query)
    named = find_place(query) or find_place(" ".join(words))
    scored = []
    for place, count in zip(places(), counts):
        if category and place["category"] != category:
            continue
        if district and place["district"].lower() != district.strip().lower():
            continue
        score = 100.0 if place is named else 0.0
        name_words = set(_words(place["name"]))
        for word in words:
            if count[word]:
                rarity = math.log(1 + len(counts) / spread[word])
                score += rarity * (count[word] / (count[word] + 3)) + (5 if word in name_words else 0)
        if score or not words:
            scored.append((score, place))
    scored.sort(key=lambda pair: -pair[0])
    return [place for _, place in scored[:limit]]


def search_villages(name: str = "", district: str = "", limit: int = 20) -> list[dict]:
    """Exact names first, then names starting with the text, then names containing it.

    People type whole questions ("tell me about Ghansali") or add a valley ("Ghuttu Bhilang"),
    so when the text as typed matches nothing, the filler is dropped and then each word is tried.
    A single word must be a whole word of the name, so "can" never finds "Kot Canaal".
    """
    wanted, area = " ".join(name.lower().split()), district.strip().lower()
    if found := _match_villages(wanted, area, limit):
        return found
    words = _words(wanted)
    if words and (found := _match_villages(" ".join(words), area, limit)):
        return found
    long = [w for w in words if len(w) > 2]
    for whole_name in (True, False):  # a word that is a village's full name wins
        for word in long:
            found = [v for v in _match_villages(word, area, 500)
                     if (v["name"].lower() == word if whole_name else word in v["name"].lower().split())]
            if found:
                return found[:limit]
    return []


def _match_villages(wanted: str, area: str, limit: int) -> list[dict]:
    found = []
    for village in villages():
        if area and village["district"].lower() != area:
            continue
        label = village["name"].lower()
        if not wanted or wanted in label or wanted == village["hindi"]:
            rank = 0 if label == wanted else 1 if label.startswith(wanted) else 2
            found.append((rank, label, village))
    found.sort(key=lambda row: row[:2])
    return [village | {"map": map_link(village)} for _, _, village in found[:limit]]


def lookup(query: str, category: str = "", limit: int = 12) -> tuple[list[dict], list[dict]]:
    """For the search boxes: only places and villages that are actually named in the text.

    search_places also returns pages that merely share a word, which is fine for the chatbot to
    read through but looks like a random answer in a search box. Nothing found means "ask the bot".
    """
    typed = " ".join(query.lower().split())
    words = _words(typed)
    named = find_place(typed) or (find_place(" ".join(words)) if words else None)

    def in_name(page: dict) -> bool:
        parts = _words(page["name"])
        return bool(words) and all(any(p == w or (len(w) >= 4 and p.startswith(w)) for p in parts) for w in words)

    pages = [named] if named else []
    pages += [p for p in places() if p is not named and in_name(p)]
    pages = [p for p in pages if not category or p["category"] == category]

    def called(text: str) -> list[dict]:
        if not text:
            return []
        return [v for v in _match_villages(text, "", 500)
                if text in (v["name"].lower(), v["hindi"]) or (len(text) >= 5 and v["name"].lower().startswith(text))]

    # "temple" alone is a general word, even though a hamlet is called that. Hindi text has no `words`.
    villages_found = (called(typed) if words or not typed.isascii() else []) or called(" ".join(words))
    if not villages_found and len(words) == 2 and typed.split() == words:  # "Ghuttu Bhilang"
        villages_found = [v for v in called(words[0]) if v["name"].lower() == words[0]]
    return pages[:limit], villages_found[:5]


@lru_cache(maxsize=1)
def area_names() -> tuple[str, ...]:
    """Towns and villages a local partner can say they work in."""
    towns = {short_name(p["name"]) for p in places() if p["category"] in ("town", "prayag")}
    return tuple(sorted(towns | {v["name"] for v in villages()}))


def find_area(name: str) -> str | None:
    key = short_name(ALIASES.get((name or "").strip().lower(), name or "")).removesuffix(" Temple").lower()
    return next((area for area in area_names() if area.lower() == key), None)
