from datetime import date

import streamlit as st

from ui import common

st.title("Bookings", anchor=False)
st.caption("Unanswered requests come first, so you can call the guide or driver.")
try:
    items = common.api("GET", "/admin/bookings")
except common.ApiError as error:
    st.error(str(error))
    st.stop()
if not items:
    st.info("No requests yet.", icon=":material/inbox:")
for item in items:
    status = common.status_of(item)
    with st.container(border=True):
        st.markdown(f"**{item['title']}** · {date.fromisoformat(item['travel_date']):%d %b %Y} · "
                    f"{item['travellers']} traveller(s) · ₹{item['amount']:,} a day")
        if item["details"]:
            st.markdown(f":material/route: {item['details']}")
        st.markdown(f"Traveller **{item['tourist']}**: {item['phone'] or 'no phone'}  \n"
                    f"Guide or driver: {item['partner_phone'] or 'no phone'}")
        st.caption(f"{item['reference']} · {status.title()}")
