from datetime import date

import streamlit as st

from ui import common

COLORS = {"accepted": "green", "completed": "blue", "requested": "orange",
          "declined": "red", "cancelled": "gray", "expired": "gray"}

st.title("My trips", anchor=False)

if not st.session_state.user:
    st.info("Sign in from the sidebar to see your bookings.", icon=":material/lock:")
    st.stop()


def act(path: str, success: str, **kwargs) -> None:
    try:
        common.api("POST", path, **kwargs)
        st.session_state.flash = success
    except common.ApiError as error:
        st.session_state.trip_error = str(error)


if error := st.session_state.pop("trip_error", None):
    st.error(error)

try:
    bookings = common.api("GET", "/bookings")
except common.ApiError as error:
    st.error(str(error))
    st.stop()

if not bookings:
    st.info("No requests yet.", icon=":material/explore:")
    st.page_link("app_pages/guides.py", label="Find a guide", icon=":material/hiking:")
    st.page_link("app_pages/transport.py", label="Find a vehicle", icon=":material/local_taxi:")
    st.stop()

for booking in bookings:
    number = booking["id"]
    status = common.status_of(booking)
    day = date.fromisoformat(booking["travel_date"])
    with st.container(border=True):
        info, money = st.columns([4, 1])
        icon = ":material/local_taxi:" if booking["kind"] == "vehicle" else ":material/hiking:"
        info.markdown(f"{icon} **{booking['title']}**")
        if booking["details"]:
            info.markdown(booking["details"])
        info.markdown(f":{COLORS[status]}-badge[{status.title()}] "
                      f"`{booking['reference']}` · {day:%d %b %Y} · "
                      f"{booking['travellers']} traveller(s)")
        if booking.get("partner_phone"):
            plate = f" · Vehicle {booking['number_plate']}" if booking.get("number_plate") else ""
            info.markdown(f":material/call: {booking['partner_phone']}{plate}")
        money.markdown(f"### ₹{booking['amount']:,}")
        money.caption("paid to them directly")
        with st.container(horizontal=True):
            if status in ("requested", "accepted") and day >= date.today():
                with st.popover("Cancel", icon=":material/cancel:"):
                    st.write("Cancel this booking?")
                    st.button("Yes, cancel it", key=f"cancel_{number}", on_click=act,
                              args=(f"/bookings/{number}/cancel", "Booking cancelled."))
        if status == "accepted" and day > date.today():
            st.caption("You can rate this from the day of your trip.")
        elif status == "accepted":
            with st.form(f"review_{number}", border=False, enter_to_submit=False):
                stars = st.feedback("stars", key=f"stars_{number}")
                text = st.text_input("How was it?", key=f"text_{number}")
                if st.form_submit_button("Send review"):
                    if stars is None:
                        st.warning("Pick a star rating first.")
                    else:
                        act(f"/bookings/{number}/review", "Thanks for your review!", json={"stars": stars + 1, "text": text})
                        st.rerun()
        elif booking["stars"]:
            st.caption(f"You rated this {booking['stars']}/5.")
