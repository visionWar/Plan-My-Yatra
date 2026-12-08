"""The privacy notice and the photo credits, opened from two small links on every side of the app.

Keep the notice true: change it when what the app stores or sends changes.
"""

import os
from pathlib import Path

import streamlit as st

CREDITS = Path(__file__).resolve().parent.parent / "PHOTO_CREDITS.md"


def contact() -> str:
    """Whom to write to. Set CONTACT_EMAIL where the app is hosted."""
    email = os.getenv("CONTACT_EMAIL", "").strip()
    return f"write to **{email}**" if email else "ask the person who runs this site"


@st.dialog("Privacy notice", width="large")
def _privacy() -> None:
    st.markdown(f"""
Plan My Yatra is a student's learning project, not a business. No payments are taken.

**What we keep**
- Your name, age, gender, phone number, email and username. Your password is stored only in scrambled form.
- Guide and vehicle listings, booking requests, ratings and reviews.
- Your chats with Yatra Mitra, and technical records of them to find faults.

**Who sees it**
- The admin of this site can see account details, listings and bookings, but not your password.
- A guide or driver sees your phone number only after accepting your request, and you see theirs.
- Everyone can see approved listings and their ratings, without phone or number plate.

**What goes to other companies**
- **Google (Gemini AI):** what you type to Yatra Mitra and the planner, and your username. The free AI service
  may use this to improve Google's products, and people there may read it. **Do not type private things in chat.**
  The name, age, phone and email saved in your account are not sent to the AI.
- **MongoDB Atlas** stores the records, and a hosting company runs the site.
- **Geoapify and Open-Meteo** receive place names to find maps and weather.
- Photos come from **Wikimedia** and fonts from **Google**, so those see your internet address.

**Removing your data:** to have your account and records deleted, {contact()}.
""")


@st.dialog("Photo credits", width="large")
def _credits() -> None:
    lines = CREDITS.read_text(encoding="utf-8").splitlines()
    st.markdown("Photos are from Wikimedia Commons, cropped to fit, under the licence named after each "
                "([licence texts](https://creativecommons.org/licenses/)). Place information comes from "
                "[Wikipedia](https://www.wikipedia.org/) (CC BY-SA) and "
                "[OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.")
    st.markdown("\n".join(line for line in lines if line.startswith("- ")))


def links(prefix: str) -> None:
    with st.container(horizontal=True, horizontal_alignment="center"):
        if st.button("Privacy", key=f"{prefix}_privacy", type="tertiary"):
            _privacy()
        if st.button("Photo credits", key=f"{prefix}_credits", type="tertiary"):
            _credits()
