from datetime import date

import pandas as pd
import streamlit as st

from ui import admin, common

try:
    stats = common.api("GET", "/admin/stats")
except common.ApiError as error:
    st.error(str(error))
    st.stop()

user = st.session_state.user
admin.header(f"Namaste, {(user.get('name') or user['username']).split()[0].title()}",
             f"{date.today():%A, %d %B %Y} · Plan My Yatra control room")

admin.section("Needs you")
for column, (count, icon, colour, text, button, target) in zip(st.columns(2), [
        (stats["waiting"], ":material/pending_actions:", "orange", "listings waiting for approval",
         "Review listings", "app_pages/admin_approvals.py"),
        (stats["reset_requests"], ":material/lock_reset:", "red", "forgotten passwords",
         "Help with passwords", "app_pages/admin_users.py")]):
    with column.container(border=True):
        if count:
            st.markdown(f"## :{colour}[{icon}] {count}")
            st.write(text.capitalize())
        else:
            st.markdown("## :green[:material/task_alt:] All clear")
            st.write(f"No {text}")
        if st.button(button, key=button, icon=":material/arrow_forward:", width="stretch",
                     type="primary" if count else "secondary"):
            st.switch_page(target)

admin.section("The app so far")
admin.tiles([
    ("accounts", "Accounts", stats["accounts"], "linear-gradient(140deg,#1F6F5C,#2A8A72)"),
    ("tourists", "Tourists", stats["tourists"], "linear-gradient(140deg,#8A6420,#C8912E)"),
    ("guides", "Approved guides", stats["guides"], "linear-gradient(140deg,#4C6B26,#6B8F3A)"),
    ("drivers", "Approved vehicles", stats["vehicles"], "linear-gradient(140deg,#1D5C7A,#2F7FA3)"),
])

admin.section("Look closer")
view = st.segmented_control("Chart", [":material/receipt_long: Bookings", ":material/location_city: Towns",
                                      ":material/groups: People"], key="chart",
                            default=":material/receipt_long: Bookings", label_visibility="collapsed")
if view and "Towns" in view:
    if stats["towns"]:
        st.bar_chart(pd.DataFrame.from_dict(stats["towns"], orient="index"), horizontal=True,
                     x_label="Approved listings", color=["#6B8F3A", "#2F7FA3"])
    else:
        st.info("No approved listings yet.", icon=":material/location_off:")
elif view and "People" in view:
    st.bar_chart(pd.DataFrame({"Accounts": stats["people"]}), horizontal=True, color="#C8912E")
else:
    names = ["requested", "accepted", "completed", "declined", "cancelled", "expired"]
    st.bar_chart(pd.DataFrame({"Bookings": [stats["bookings"].get(n, 0) for n in names]},
                              index=[n.title() for n in names]), color="#2A8A72")

admin.section("Latest requests")
COLORS = {"accepted": "green", "completed": "blue", "requested": "orange",
          "declined": "red", "cancelled": "gray", "expired": "gray"}
if not stats["latest"]:
    st.info("No requests yet.", icon=":material/inbox:")
for item in stats["latest"]:
    status = common.status_of(item)
    with st.container(border=True):
        st.markdown(f":{COLORS[status]}-badge[{status.title()}] **{item['title']}** · {item['tourist']} · "
                    f"{date.fromisoformat(item['travel_date']):%d %b %Y}")

with st.container(horizontal=True):
    if st.button("All bookings", icon=":material/receipt_long:"):
        st.switch_page("app_pages/admin_bookings.py")
    st.button("Refresh numbers", icon=":material/refresh:")
st.caption(f":material/database: Records are kept in {'MongoDB' if stats['database'] == 'mongodb' else 'SQLite'}. "
           f"{stats['paused']} listing(s) paused by their owners.")
