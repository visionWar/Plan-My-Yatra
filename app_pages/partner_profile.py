import streamlit as st

from ui import common, forms


def first_view() -> str:
    """What they came to register, or what they already have."""
    door = st.session_state.door
    if door in ("guide", "vehicle"):
        return door.title()
    try:
        mine = common.api("GET", "/partner/listings")
    except common.ApiError:
        return "Guide"
    return "Vehicle" if mine["vehicles"] and not mine["guide"] else "Guide"


st.title("My profile", anchor=False)
common.show_partner_error()
if "profile_view" not in st.session_state:
    st.session_state.profile_view = first_view()
view = st.segmented_control("Profile", ["Guide", "Vehicle"], key="profile_view", label_visibility="collapsed")
if view == "Vehicle":
    forms.vehicle_form()
else:
    forms.guide_form()
