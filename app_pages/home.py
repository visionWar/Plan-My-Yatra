import random
from datetime import date

import streamlit as st

from ui import common, photos

# heading -> [(label, one line, page name in the knowledge base)]
SECTIONS = {
    ":material/temple_hindu: Char Dham": [
        ("Yamunotri", "Source of the Yamuna", "Yamunotri Temple"),
        ("Gangotri", "Seat of the Ganga", "Gangotri"),
        ("Kedarnath", "Shiva among the snows", "Kedarnath Temple"),
        ("Badrinath", "Home of Badri Vishal", "Badrinath Temple"),
    ],
    ":material/ac_unit: Snow and hills": [
        ("Auli", "Ski slopes and big views", "Auli, India"),
        ("Mussoorie", "Queen of the hills", "Mussoorie"),
        ("Nainital", "A town around its lake", "Nainital"),
        ("Munsiari", "Face to face with the peaks", "Munsiari"),
        ("Lansdowne", "A quiet cantonment town", "Lansdowne, India"),
        ("Kausani", "Known for its mountain views", "Kausani"),
        ("Mukteshwar", "High in the Kumaon hills", "Mukteshwar"),
        ("Bhimtal", "Lake town of Kumaon", "Bhimtal"),
    ],
    ":material/hiking: Treks and wildlife": [
        ("Valley of Flowers", "A meadow in bloom", "Valley of Flowers National Park"),
        ("Deoria Tal", "A mirror for Chaukhamba", "Deoria Tal"),
        ("Kedarkantha", "A favourite winter trek", "Kedarkantha"),
        ("Jim Corbett", "Tiger country", "Jim Corbett National Park"),
        ("Chopta", "Meadows and evergreen forest", "Chopta"),
        ("Har Ki Doon", "A cradle-shaped valley", "Har Ki Doon"),
        ("Dayara Bugyal", "A wide high meadow", "Dayara Bugyal"),
        ("Roopkund", "The lake of skeletons", "Roopkund"),
    ],
    ":material/water: Faith and rivers": [
        ("Haridwar", "Evening Ganga aarti", "Haridwar"),
        ("Rishikesh", "Yoga by the Ganga", "Rishikesh"),
        ("Devprayag", "Where the Ganga gets her name", "Devprayag"),
        ("Tungnath", "A high Shiva temple", "Tungnath"),
        ("Kainchi Dham", "Neem Karoli Baba's ashram", "Kainchi Dham"),
        ("Hemkund Sahib", "A gurdwara high in Chamoli", "Gurdwara Hemkund Sahib"),
        ("Patal Bhuvaneshwar", "A temple inside a cave", "Patal Bhuvaneshwar"),
        ("Triyuginarayan", "An old temple in Rudraprayag", "Triyuginarayan Temple"),
    ],
    ":material/account_balance: Old towns and heritage": [
        ("Almora", "Old hill town of Kumaon", "Almora"),
        ("Mana", "A high village in Chamoli", "Mana, Chamoli"),
        ("Baijnath", "Temples by the Gomati", "Baijnath, Uttarakhand"),
        ("Lakhamandal", "Ancient temples of Jaunsar-Bawar", "Lakhamandal"),
        ("Katarmal", "A village in Almora district", "Katarmal"),
        ("Pithoragarh", "Himalayan town of the east", "Pithoragarh"),
        ("Surkanda Devi", "A hilltop shrine near Dhanaulti", "Surkanda Devi"),
        ("Tehri Dam", "The great dam on the Bhagirathi", "Tehri Dam"),
    ],
}

trip = st.session_state.trip

photos.banner("Plan My Yatra", "Dhams, villages, treks and local people of Uttarakhand, in one friendly chat.",
              "Garhwal division", eyebrow="देवभूमि उत्तराखंड में आपका स्वागत है", height=300)


def open_page(target: str, **state) -> None:
    st.session_state.update(state)
    st.switch_page(target)


@st.dialog("Discover", width="large")
def place_window(label: str, line: str, page: str) -> None:
    """Everything about one place, with the next steps one click away."""
    try:
        found = common.api("GET", "/search", params={"query": page})["places"]
    except common.ApiError as error:
        st.error(str(error))
        return
    st.subheader(label, anchor=False)
    st.caption(line)
    if found:
        place = found[0]
        photos.picture(place, f"Photo of {label}", height=300)
        if place.get("season"):
            st.warning(place["season"], icon=":material/event_busy:")
        about = place["about"]
        st.text(about if len(about) <= 600 else about[:600].rsplit(" ", 1)[0] + "...")
    known = label in common.areas()
    with st.container(horizontal=True):
        if st.button("Ask Yatra Mitra", type="primary", icon=":material/forum:"):
            open_page("app_pages/chat.py", ask_chat=f"Tell me about {label}")
        if st.button("Read more", icon=":material/menu_book:"):
            open_page("app_pages/explore.py", ex_query=page, ex_view="Places")
        if known and st.button("Plan a trip here", icon=":material/event_note:"):
            trip["destination"] = label
            open_page("app_pages/planner.py")
        weather = known and st.button("Weather now", icon=":material/partly_cloudy_day:")
        if found and found[0]["map"]:
            st.link_button("Map", found[0]["map"], icon=":material/map:")
    if weather:
        try:
            report = common.api("GET", "/weather", params={"name": label})
        except common.ApiError as error:
            st.warning(str(error))
        else:
            st.metric(f"{report['place']} now", f"{report['now']['temperature_c']} °C", report["now"]["sky"],
                      delta_color="off", delta_arrow="off")
            st.caption("[Weather data by Open-Meteo.com](https://open-meteo.com/)")


def known_place(name: str) -> str | None:
    return next((area for area in common.areas() if area.lower() == name.strip().lower()), None)


def go(found: dict) -> None:
    """Fill in the planner with a trip and open it."""
    destination = known_place(found["destination"])
    if not destination:
        st.warning(f"I don't know '{found['destination']}' as a place in Uttarakhand.")
        return
    st.session_state.pop("almost", None)
    trip.update(origin=known_place(found["origin"]) or found["origin"].title(), destination=destination,
                travel_date=date.fromisoformat(found["travel_date"]), travellers=found["travellers"])
    open_page("app_pages/planner.py")


def understood(draft: dict) -> str:
    """What we got from their words, said back in their own kind of language."""
    origin = known_place(draft["origin"]) or draft["origin"].title()
    destination = known_place(draft["destination"]) or draft["destination"].title()
    people = draft.get("travellers")
    words = set(draft["text"].lower().split())
    if any("\u0900" <= letter <= "\u097f" for letter in draft["text"]):
        return f"समझ गया: {origin} से {destination}" + (f", {people} लोग" if people else "") + "। किस दिन जाना है?"
    if words & {"se", "jana", "jaana", "hai", "h", "log", "hafte", "kal", "ko", "mujhe"}:
        return f"Samajh gaya: {origin} se {destination}" + (f", {people} log" if people else "") + ". Kis din jaana hai?"
    many = f", {people} traveller(s)" if people else ""
    return f"Got it: {origin} to {destination}{many}. Which day do you want to go?"


def ask_the_day(draft: dict) -> None:
    st.info(understood(draft), icon=":material/event:")
    day = st.date_input("Travel date", value=None, min_value=date.today(), format="DD/MM/YYYY", key="almost_day")
    if st.button("Plan this trip", type="primary", icon=":material/event_available:", disabled=not day):
        go({"origin": draft["origin"], "destination": draft["destination"], "travel_date": day.isoformat(),
            "travellers": draft.get("travellers") or trip["travellers"]})


with st.container(border=True):
    st.subheader(":material/travel_explore: Where is your heart taking you?", anchor=False)
    with st.form("search", border=False, enter_to_submit=False):
        text = st.text_input("Search", placeholder="Tungnath, Munsiari, valley of flowers, a village name...",
                             label_visibility="collapsed", max_chars=500)
        searched = st.form_submit_button("Search Uttarakhand", type="primary", icon=":material/search:", width="stretch")
    if searched and text.strip():
        try:
            found = common.api("GET", "/search", params={"query": text.strip()})
        except common.ApiError as error:
            st.error(str(error))
        else:
            if found["places"] or found["villages"]:
                st.session_state.pop("unmatched", None)
                open_page("app_pages/explore.py", ex_query=text.strip(), ex_view="Places")
            st.session_state.unmatched = text.strip()
    if question := st.session_state.get("unmatched"):
        common.offer_chat(question, key="home_ask")

    with st.expander("Or describe your trip, in English or Hinglish", icon=":material/auto_awesome:"):
        with st.form("describe", border=False, enter_to_submit=False):
            plan = st.text_input("Your trip", placeholder="agle hafte Delhi se Auli jaana hai, 2 log")
            submitted = st.form_submit_button("Understand my trip", icon=":material/psychology:")
        if submitted and plan.strip():
            st.session_state.pop("almost", None)
            try:
                with st.spinner("Reading your plan..."):
                    result = common.api("POST", "/extract", json={"text": plan})
            except common.ApiError as error:
                st.error(str(error))
            else:
                found, draft = result["trip"], result.get("draft") or {}
                origin, destination = draft.get("origin"), draft.get("destination")
                if found:
                    go(found)
                elif origin and destination and not draft.get("travel_date"):
                    st.session_state.almost = draft | {"text": plan}  # only the day is missing
                else:
                    st.info(result["question"], icon=":material/help:")
        if almost := st.session_state.get("almost"):
            ask_the_day(almost)

title, surprise = st.columns([4, 1], vertical_alignment="bottom")
title.subheader("What is calling you?", anchor=False)
if surprise.button("Surprise me", icon=":material/casino:", width="stretch"):
    place_window(*random.choice([place for group in SECTIONS.values() for place in group]))

for heading, items in SECTIONS.items():
    st.subheader(heading, anchor=False)
    if "Char Dham" in heading:
        try:
            st.caption(common.api("GET", "/links")["season"])
        except common.ApiError as error:
            st.error(str(error))
    found = {card["name"]: card for card in photos.cards([page for _, _, page in items])}
    for first in range(0, len(items), 4):
        for column, (label, line, page) in zip(st.columns(4), items[first:first + 4]):
            with column:
                photos.tile(found.get(page, {}), label, line)
                if st.button("Open", key=f"go_{page}", width="stretch", icon=":material/arrow_forward:"):
                    place_window(label, line, page)

st.space("medium")
st.subheader("What you can do here", anchor=False)
features = [
    (":orange[:material/forum:]", "Ask Yatra Mitra", "Temples, towns and treks, with sources.", "app_pages/chat.py"),
    (":green[:material/holiday_village:]", "Find any village", "Search by name or district, see it on a map.", "app_pages/explore.py"),
    (":blue[:material/local_taxi:]", "Hire a ride", "Local taxis and jeeps with drivers.", "app_pages/transport.py"),
    (":red[:material/hiking:]", "Meet a local guide", "Request a registered guide and pay directly.", "app_pages/guides.py"),
]
for column, (icon, title, line, target) in zip(st.columns(4), features):
    with column.container(border=True, height="stretch"):
        st.markdown(f"## {icon}")
        st.markdown(f"**{title}**  \n{line}")
        st.page_link(target, label="Open", icon=":material/arrow_forward:")
