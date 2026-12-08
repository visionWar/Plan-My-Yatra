"""Build knowledge/places.json and knowledge/villages.json from open data.

    python scripts/import_knowledge.py villages
    python scripts/import_knowledge.py photos          (picture addresses and credits)
    python scripts/import_knowledge.py places          (add --fresh to re-read every page)

Places come from Wikipedia (CC BY-SA 4.0). Villages come from OpenStreetMap (ODbL).
Run it again whenever you want fresher text, then restart the app.
"""

import json
import math
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "knowledge"
HEADERS = {"User-Agent": "travel-knowledge-importer/0.1"}
WIKI = "https://en.wikipedia.org/w/api.php"
OVERPASS = "https://overpass-api.de/api/interpreter"
MAX_TEXT = 7000
SKIP_SECTIONS = {"references", "external links", "see also", "further reading", "notes", "gallery",
                 "bibliography", "sources", "citations", "notable people", "politics", "in popular culture"}

# category -> Wikipedia titles. "Title|Display name" renames a page in the app.
PLACES = {
    "char-dham": ["Badrinath Temple", "Kedarnath Temple", "Gangotri", "Yamunotri Temple"],
    "panch-kedar": ["Tungnath", "Rudranath", "Madhyamaheshwar", "Kalpeshwar", "Panch Kedar"],
    "panch-badri": ["Sapta Badri"],
    "temple": [
        "Hemkund Sahib", "Triyuginarayan Temple", "Jageshwar", "Baijnath, Uttarakhand", "Bagnath Temple",
        "Patal Bhuvaneshwar", "Golu Devata", "Kainchi Dham",
        "Mansa Devi Temple, Haridwar", "Chandi Devi Temple, Haridwar", "Neelkanth Mahadev Temple",
        "Dhari Devi", "Surkanda Devi", "Chandrabadani Devi", "Purnagiri", "Lakhamandal",
        "Mahasu Devta Temple", "Tapkeshwar Temple", "Nanakmatta", "Piran Kaliyar Sharif",
        "Katarmal", "Dwarahat",
    ],
    "prayag": ["Devprayag", "Rudraprayag", "Karnaprayag", "Nandprayag", "Vishnuprayag", "Panch Prayag"],
    "town": [
        "Haridwar", "Rishikesh", "Dehradun", "Mussoorie", "Nainital", "Almora", "Ranikhet", "Kausani",
        "Pithoragarh", "Munsiari", "Chaukori", "Bageshwar", "Champawat", "Lohaghat", "Mukteshwar",
        "Bhimtal", "New Tehri", "Chamba, Uttarakhand", "Dhanaulti", "Chakrata", "Auli, India",
        "Joshimath", "Chopta", "Pauri", "Lansdowne, India", "Uttarkashi", "Harsil", "Sankri",
        "Guptakashi", "Ukhimath", "Gaurikund", "Sonprayag", "Govindghat", "Mana, Uttarakhand",
        "Kotdwar", "Ramnagar, Nainital", "Haldwani", "Kathgodam", "Rudrapur, Uttarakhand",
        "Badrinath", "Kedarnath", "Gangotri", "Yamunotri",
    ],
    "nature": [
        "Valley of Flowers National Park", "Jim Corbett National Park", "Rajaji National Park",
        "Nanda Devi National Park", "Nanda Devi", "Roopkund", "Har Ki Dun", "Kedarkantha",
        "Pindari Glacier", "Dodital", "Dayara Bugyal", "Gaumukh", "Satopanth Tal", "Deoria Tal",
        "Tehri Dam", "Om Parvat", "Adi Kailash", "Binsar Wildlife Sanctuary",
    ],
    "culture": ["Nanda Devi Raj Jat", "Haridwar Kumbh Mela", "Uttarakhand", "Garhwal division",
                "Kumaon division", "Chota Char Dham"],
}


def get(url: str, **params) -> dict:
    for attempt in range(8):
        response = requests.get(url, params=params, headers=HEADERS, timeout=200)
        if response.status_code in (429, 502, 503, 504):
            time.sleep(20 * (attempt + 1))
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError(f"{url} is busy, try again later")


def overpass(query: str) -> list[dict]:
    return get(OVERPASS, data=f"[out:json][timeout:180];{query}")["elements"]


def villages() -> None:
    districts = overpass('area["ISO3166-2"="IN-UK"]->.s;rel(area.s)["boundary"="administrative"]["admin_level"="5"];out tags;')
    rows, seen = [], set()
    for district in districts:
        tags = district["tags"]
        name = (tags.get("name:en") or tags["name"]).removesuffix(" district").removesuffix(" District")
        nodes = overpass(f'area({3600000000 + district["id"]})->.d;node(area.d)["place"~"^(city|town|village|hamlet)$"]["name"];out;')
        added = 0
        for node in nodes:
            t = node["tags"]
            label = t.get("name:en") or t["name"]
            if node["id"] in seen:
                continue
            seen.add(node["id"])
            added += 1
            rows.append({"name": label, "hindi": t.get("name:hi", ""), "district": name, "kind": t["place"],
                         "lat": round(node["lat"], 5), "lon": round(node["lon"], 5)})
        print(f"{name}: {added}")
        time.sleep(20)
    rows.sort(key=lambda r: (r["district"], r["name"]))
    save("villages.json", {"source": "OpenStreetMap contributors (ODbL)", "fetched": str(date.today()), "villages": rows})


def trim(text: str) -> str:
    """Drop reference-style sections and keep the text short enough to give to the model."""
    parts, keep = re.split(r"\n(?===)", text), []
    skipping = 0
    for part in parts:
        heading = re.match(r"(=+)\s*(.*?)\s*=+", part)
        level = len(heading.group(1)) if heading else 0
        if skipping and level > skipping:
            continue
        skipping = level if heading and heading.group(2).lower() in SKIP_SECTIONS else 0
        body = part[heading.end():].strip() if heading else part.strip()
        if not skipping and body:
            keep.append(f"{heading.group(2)}: {body}" if heading else body)
    result = re.sub(r"\n{2,}", "\n", "\n".join(keep))
    return result if len(result) <= MAX_TEXT else result[:MAX_TEXT].rsplit(". ", 1)[0] + "."


def nearest_district(lat: float, lon: float, points: list[dict]) -> str:
    def far(p):
        return (p["lat"] - lat) ** 2 + ((p["lon"] - lon) * math.cos(math.radians(lat))) ** 2

    best = min(points, key=far)
    return best["district"] if far(best) < 0.15 ** 2 else ""


def places() -> None:
    village_file = OUT / "villages.json"
    points = json.loads(village_file.read_text(encoding="utf-8"))["villages"] if village_file.exists() else []
    old_file = OUT / "places.json"
    old = {} if "--fresh" in sys.argv or not old_file.exists() else {
        r["asked"]: r for r in json.loads(old_file.read_text(encoding="utf-8"))["places"]}
    rows, missing, seen = [], [], {}
    for category, titles in PLACES.items():
        for title in titles:
            wanted, _, shown = title.partition("|")
            if wanted in old:
                row = old[wanted] | {"category": category}
                if row["lat"] and points:
                    row["district"] = nearest_district(row["lat"], row["lon"], points)
                seen[row["name"]] = wanted
                rows.append(row)
                continue
            page = get(WIKI, action="query", format="json", formatversion=2, redirects=1, titles=wanted,
                       prop="extracts|coordinates|info", explaintext=1, inprop="url")["query"]["pages"][0]
            time.sleep(2)
            if page.get("missing") or not page.get("extract"):
                missing.append(wanted)
                continue
            if page["title"] in seen:
                print(f"  duplicate: {wanted} -> {page['title']} (already under {seen[page['title']]})")
                continue
            seen[page["title"]] = wanted
            where = (page.get("coordinates") or [{}])[0]
            lat, lon = where.get("lat"), where.get("lon")
            rows.append({
                "name": shown or page["title"], "asked": wanted, "category": category,
                "district": nearest_district(lat, lon, points) if lat and points else "",
                "lat": lat, "lon": lon, "text": trim(page["extract"]), "url": page["fullurl"],
            })
    print("missing:", missing)
    for r in rows:
        print(f"{r['category']:<12} {r['asked']} -> {r['name']} [{r['district']}] {len(r['text'])}: {r['text'][:90]!r}")
    save("places.json", {"source": "Wikipedia contributors (CC BY-SA 4.0)", "fetched": str(date.today()), "places": rows})


FREE = ("cc ", "cc-", "cc0", "public domain", "gfdl")


def photos() -> None:
    """The lead picture of each place article: only its web address and credit, no image files."""
    places_ = json.loads((OUT / "places.json").read_text(encoding="utf-8"))["places"]
    files = {}
    for start in range(0, len(places_), 40):
        batch = [p["name"] for p in places_[start:start + 40]]
        pages = get(WIKI, action="query", format="json", formatversion=2, titles="|".join(batch),
                    prop="pageimages", piprop="name", pilimit=50)["query"]["pages"]
        files |= {p["title"]: "File:" + p["pageimage"].replace("_", " ") for p in pages
                  if p.get("pageimage", "").lower().endswith((".jpg", ".jpeg"))}
        time.sleep(2)
    info, names = {}, sorted(set(files.values()))
    for start in range(0, len(names), 40):
        pages = get(WIKI, action="query", format="json", formatversion=2, titles="|".join(names[start:start + 40]),
                    prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=960)["query"]["pages"]
        info |= {p["title"]: p["imageinfo"][0] for p in pages if p.get("imageinfo")}
        time.sleep(2)
    result = {}
    for place, file in files.items():
        data = info.get(file, {})
        meta = data.get("extmetadata", {})
        licence = meta.get("LicenseShortName", {}).get("value", "")
        if "/wikipedia/commons/" not in data.get("thumburl", "") or not licence.lower().startswith(FREE):
            continue
        author = " ".join(re.sub(r"<[^>]+>", " ", meta.get("Artist", {}).get("value", "")).split())
        result[place] = {"url": data["thumburl"], "page": data["descriptionurl"], "licence": licence,
                         "author": author[:60] or "Wikimedia Commons"}
        print(f"{place:<34} {licence:<14} {file[5:70]}")
    save("photos.json", {"source": "Wikimedia Commons", "fetched": str(date.today()), "places": result})


def save(name: str, content: dict) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps(content, ensure_ascii=False, indent=0), encoding="utf-8")
    print("saved", name, len(content.get("places", content.get("villages", []))))


if __name__ == "__main__":
    {"places": places, "villages": villages, "photos": photos}[sys.argv[1]]()
