"""The partner portal's forms: registering, and changing a listing afterwards."""

import streamlit as st

from . import common

LANGUAGES = ["English", "Hindi", "Garhwali", "Kumaoni", "Jaunsari"]
SPECIALITIES = ["pilgrimage", "trekking", "birding", "wildlife", "photography", "yoga", "adventure", "culture"]
TYPES = ["Taxi car", "SUV or jeep", "Tempo Traveller", "Mini bus"]
ROUTES = ["Char Dham", "Kedarnath", "Badrinath", "Gangotri", "Yamunotri", "Haridwar", "Rishikesh",
          "Dehradun airport", "Mussoorie", "Nainital", "Auli", "Tehri"]


def _mine(key: str):
    try:
        return common.api("GET", "/partner/listings")[key]
    except common.ApiError as error:
        st.error(str(error))
        st.stop()


def _registered() -> None:
    user = st.session_state.user
    user["role"] = "admin" if user["role"] == "admin" else "guide"
    st.rerun()


def _switch(path: str, key: str) -> None:
    on = st.session_state[key]
    common.act(path, "You are taking requests again." if on else "Paused. Travellers cannot see or book you now.",
               json={"available": on})


def _manage(kind: str, item: dict, low: int, high: int) -> None:
    """The availability switch, and a small form for price and phone."""
    key = f"{kind}_{item['id']}"
    path = f"/partner/listings/{kind}/{item['id']}"
    st.toggle("I'm available for new requests", item["available"], key=f"open_{key}",
              on_change=_switch, args=(path, f"open_{key}"))
    if not item["available"]:
        st.warning("You are hidden from travellers. Requests already sent to you stay.", icon=":material/pause_circle:")
    with st.expander(f"Change price or phone (now ₹{item['rate_per_day_inr']:,} a day)", icon=":material/edit:"):
        with st.form(f"edit_{key}", border=False, enter_to_submit=False):
            rate = st.number_input("Rate per day (₹)", low, high, item["rate_per_day_inr"], 100, key=f"rate_{key}")
            phone = st.text_input("Phone travellers call", item["phone"], key=f"phone_{key}")
            save = st.form_submit_button("Save changes", icon=":material/save:")
        st.caption("A new price is for new requests only.")
        if save:
            try:
                common.api("POST", path, json={"rate_per_day_inr": rate, "phone": phone})
            except common.ApiError as error:
                st.error(str(error))
            else:
                st.session_state.flash = "Saved."
                st.rerun()


def guide_form() -> None:
    """The guide's status if already registered, otherwise the form."""
    if not st.session_state.user:
        st.info("Sign in from the sidebar to register as a guide.", icon=":material/lock:")
        return
    if mine := _mine("guide"):
        common.listing_status(f"{mine['name']}, guide in {mine['city']}", mine["verified"], mine["available"])
        _manage("guides", mine, 200, 50000)
        return
    # Outside the form, so the "Others" box can open as soon as it is chosen.
    left, right = st.columns(2)
    with left:
        languages = common.pick("Languages you speak", LANGUAGES, "Your other languages")
    with right:
        specialities = common.pick("Your specialities", SPECIALITIES, "Your other specialities", str.capitalize)
    with st.form("register_guide", enter_to_submit=False):
        a, b = st.columns(2)
        name = a.text_input("Your name")
        city = b.selectbox("Town or village you guide in", common.areas(), index=None, placeholder="Type to search")
        rate = a.number_input("Rate per day (₹)", 200, 50000, 1500, 100)
        phone = b.text_input("Phone", help="Required. Shared with a traveller only after you accept their request")
        bio = st.text_area("About you", max_chars=500)
        submitted = st.form_submit_button("Register", type="primary", icon=":material/how_to_reg:")
    if submitted:
        try:
            common.api("POST", "/guides", json={"name": name, "city": city or "", "languages": languages,
                                                "specialities": specialities, "rate_per_day_inr": rate,
                                                "bio": bio, "phone": phone})
        except common.ApiError as error:
            st.error(str(error))
        else:
            _registered()


def vehicle_form() -> None:
    """The owner's vehicles with their status, and the form to add one."""
    if not st.session_state.user:
        st.info("Sign in from the sidebar to list a vehicle.", icon=":material/lock:")
        return
    mine = _mine("vehicles")
    for vehicle in mine:
        with st.container(border=True):
            common.listing_status(f"{vehicle['vehicle_type']} {vehicle['number_plate']}, {vehicle['city']}",
                                  vehicle["verified"], vehicle["available"])
            _manage("vehicles", vehicle, 500, 100000)
    if mine and not st.session_state.get("add_vehicle"):
        st.button("List another vehicle", icon=":material/add:",
                  on_click=lambda: st.session_state.update(add_vehicle=True))
        return
    st.caption("For vehicles with a commercial permit, hired out with a driver.")
    # Outside the form, so the "Others" box can open as soon as it is chosen.
    routes = common.pick("Routes you usually drive", ROUTES, "Your other routes")
    with st.form("list_vehicle", enter_to_submit=False):
        a, b = st.columns(2)
        owner = a.text_input("Your name")
        kind = b.selectbox("Vehicle type", TYPES)
        plate = a.text_input("Vehicle number", placeholder="UK 07 TA 1234")
        seats = b.number_input("Passenger seats", 1, 30, 4)
        city = a.selectbox("Town or village you start from", common.areas(), index=None, placeholder="Type to search")
        rate = b.number_input("Rate per day (₹)", 500, 100000, 3000, 100)
        phone = a.text_input("Phone", help="Shared with a traveller only after you accept their request")
        submitted = st.form_submit_button("List my vehicle", type="primary", icon=":material/add:")
    if submitted:
        try:
            common.api("POST", "/vehicles", json={
                "owner_name": owner, "vehicle_type": kind, "number_plate": plate, "seats": seats,
                "city": city or "", "routes": routes.replace(",", ", "), "rate_per_day_inr": rate, "phone": phone})
        except common.ApiError as error:
            st.error(str(error))
        else:
            st.session_state.add_vehicle = False
            _registered()
