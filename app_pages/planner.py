import calendar
import re

import streamlit as st

from ui import common, photos

names = common.areas()
trip = st.session_state.trip

default = names.index(trip["destination"]) if trip["destination"] in names else None

photos.banner("Trip planner", "Your days and your bag, sorted.", "Deoria Tal")
view = st.segmented_control("Planner", ["Itinerary", "Packing list"], default="Itinerary", label_visibility="collapsed")

if view == "Packing list":
    with st.form("packing_form", enter_to_submit=False):
        a, b, c = st.columns(3)
        destination = a.selectbox("Destination", names, index=default, placeholder="Choose your destination")
        month = b.selectbox("Month", list(calendar.month_name)[1:], index=trip["travel_date"].month - 1)
        days = c.number_input("Days", 1, 30, 4)
        activities = st.text_input("What will you do?", placeholder="trekking, temple visits, photography")
        submitted = st.form_submit_button("Make my list", type="primary", icon=":material/checklist:")
    if submitted and not destination:
        st.warning("Please choose your destination.", icon=":material/location_on:")
    elif submitted:
        try:
            with st.spinner("Packing your bags..."):
                result = common.api("POST", "/plan/packing", json={
                    "destination": destination, "month": month, "days": days, "activities": activities})
            st.session_state.packing = {"text": result["text"], "run": st.session_state.get("packing", {}).get("run", 0) + 1}
            st.session_state.to_result = True
        except common.ApiError as error:
            st.error(str(error))
    if packing := st.session_state.get("packing"):
        done = total = 0
        common.mark("result")
        with st.container(border=True):
            for number, line in enumerate(packing["text"].splitlines()):
                item = re.match(r"^\s*(?:[-*]\s*)?\[ ?\]\s*(.+)$", line)
                if item:
                    total += 1
                    done += st.checkbox(item[1], key=f"pack_{packing['run']}_{number}")
                elif line.strip():
                    st.markdown(line)
        if total:
            st.progress(done / total, text=f"{done} of {total} packed")
        st.download_button("Download list", packing["text"], "packing-list.txt", icon=":material/download:")

else:
    with st.form("itinerary_form", enter_to_submit=False):
        a, b = st.columns(2)
        origin = a.text_input("Starting from", trip["origin"], max_chars=60, placeholder="Where are you starting from?")
        destination = b.selectbox("Destination", names, index=default, placeholder="Choose your destination")
        c, d, e = st.columns(3)
        days = c.slider("Days", 1, 14, 3)
        travellers = d.number_input("Travellers", 1, 9, trip["travellers"])
        budget = e.number_input("Total budget (₹)", 1000, 1_000_000, 12000, 1000)
        interests = st.pills("What do you love?", ["Spiritual", "Nature", "Trekking", "Wildlife", "Culture", "Food", "Adventure"],
                             selection_mode="multi", default=["Spiritual", "Nature"])
        submitted = st.form_submit_button("Plan my days", type="primary", icon=":material/auto_awesome:")
    if submitted and not destination:
        st.warning("Please choose your destination.", icon=":material/location_on:")
    elif submitted and not (origin or "").strip():
        st.warning("Please type where you are starting from.", icon=":material/trip_origin:")
    elif submitted:
        try:
            with st.spinner("Drawing up your days..."):
                st.session_state.itinerary = common.api("POST", "/plan/itinerary", json={
                    "origin": origin, "destination": destination, "days": days, "travellers": travellers,
                    "budget": budget, "interests": ", ".join(interests)})["text"]
            st.session_state.to_result = True
        except common.ApiError as error:
            st.error(str(error))
    if text := st.session_state.get("itinerary"):
        common.mark("result")
        with st.container(border=True):
            st.markdown(text)
        st.caption("Costs are estimates written by AI. Check live prices before you travel.")
        st.download_button("Download itinerary", text, "itinerary.md", icon=":material/download:")

if st.session_state.pop("to_result", False):
    common.jump_to("result")
