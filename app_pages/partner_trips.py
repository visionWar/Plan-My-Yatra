from datetime import date

import streamlit as st

from ui import common

st.title("Upcoming trips", anchor=False)
try:
    items = common.api("GET", "/partner/requests")
except common.ApiError as error:
    st.error(str(error))
    st.stop()


def coming(item: dict) -> bool:
    return item["status"] == "accepted" and date.fromisoformat(item["travel_date"]) >= date.today()


upcoming = sorted((x for x in items if coming(x)), key=lambda x: x["travel_date"])
if not upcoming:
    st.info("Nothing booked ahead yet.", icon=":material/event_available:")
for item in upcoming:
    with st.container(border=True):
        common.request_details(item)

today = date.today().isoformat()
earlier = [x for x in items if not coming(x) and not (x["status"] == "requested" and x["travel_date"] >= today)]
if earlier:
    with st.expander(f"Earlier and closed ({len(earlier)})", icon=":material/history:"):
        for item in earlier:
            with st.container(border=True):
                common.request_details(item)
