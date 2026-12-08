import streamlit as st

from ui import admin, common

st.title("Approvals", anchor=False)
st.caption("Check ID, and for vehicles the commercial permit, insurance and driving licence, outside the app.")
common.show_partner_error()
try:
    waiting = admin.listings(approved=False)
except common.ApiError as error:
    st.error(str(error))
    st.stop()
if not waiting:
    st.success("Nobody is waiting.", icon=":material/done_all:")
for kind, item in waiting:
    admin.listing_card(kind, item, approved=False)
