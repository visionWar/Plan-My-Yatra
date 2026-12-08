"""The front door: nothing else is shown until the visitor says who they are."""

import streamlit as st

from . import common, photos

# key -> (icon, title, one line, button, photo)
DOORS = {
    "traveller": (":material/luggage:", "I'm travelling", "Ask, explore, plan and book local people.", "I'm a traveller", "Auli, India"),
    "guide": (":material/hiking:", "I'm a guide", "Get requests from travellers in your area.", "I'm a local guide", "Tungnath"),
    "vehicle": (":material/local_taxi:", "I have a vehicle", "Taxi, jeep or traveller with a driver.", "I'm a driver", "Joshimath"),
}


def show() -> None:
    # A line here, because after signing out the side panel would otherwise stay open and empty.
    st.sidebar.caption("Welcome! Choose how you are visiting to begin.")
    photos.banner("Welcome to Plan My Yatra", "Dhams, villages, treks and local people of Uttarakhand.",
                  "Garhwal division", eyebrow="देवभूमि उत्तराखंड में आपका स्वागत है", height=250)
    door = st.session_state.door
    found = {card["name"]: card for card in photos.cards([place for *_, place in DOORS.values()])}
    for column, (key, (icon, title, line, label, place)) in zip(st.columns(3), DOORS.items()):
        with column:
            photos.tile(found.get(place, {}), title, line, height=200)
            st.button(label, key=f"door_{key}", type="primary" if door == key else "secondary", icon=icon,
                      width="stretch", on_click=st.session_state.update, kwargs={"door": key, "to_sign_in": True})
    if not door:
        return
    common.mark("sign-in")
    with st.container(border=True):
        st.subheader("Sign in or create an account", anchor=False)
        st.caption("New here? Open the Create account tab.")
        common.auth_form("gate")
        if door == "traveller":
            st.button("Look around first, without signing in", icon=":material/visibility:", width="stretch",
                      on_click=st.session_state.update, kwargs={"mode": "traveller", "to_top": True})
    if st.session_state.pop("to_sign_in", False):
        common.jump_to("sign-in")
