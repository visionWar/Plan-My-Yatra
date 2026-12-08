from datetime import date

import streamlit as st

from ui import common

if st.session_state.user["role"] == "tourist":  # came in as a partner but has not registered yet
    st.switch_page("app_pages/partner_profile.py")

st.title("New requests", anchor=False)
common.show_partner_error()
try:
    items = common.api("GET", "/partner/requests")
except common.ApiError as error:
    st.error(str(error))
    st.stop()
waiting = [x for x in items if x["status"] == "requested" and date.fromisoformat(x["travel_date"]) >= date.today()]
if not waiting:
    st.info("No new requests. They will appear here when a traveller books you.", icon=":material/inbox:")
for item in waiting:
    with st.container(border=True):
        common.request_details(item)
        path = f"/partner/requests/{item['id']}"
        with st.container(horizontal=True):
            st.button("Accept", key=f"yes_{item['id']}", type="primary", icon=":material/check:", on_click=common.act,
                      args=(path, "Accepted."), kwargs={"params": {"accept": True}})
            st.button("Decline", key=f"no_{item['id']}", icon=":material/close:", on_click=common.act,
                      args=(path, "Declined."), kwargs={"params": {"accept": False}})
st.button("Check for new requests", icon=":material/refresh:")
