"""Plan My Yatra web interface. Start everything with: python run.py"""

import streamlit as st

from ui import art, common, legal, welcome

st.set_page_config(page_title="Plan My Yatra", page_icon=":material/landscape:", layout="wide",
                   initial_sidebar_state="expanded")
common.init_state()

# Asked first: if the sign-in has expired this signs out, and the lines below must see that.
waiting = common.new_requests() if st.session_state.mode == "partner" and st.session_state.user else 0
user, mode = st.session_state.user, st.session_state.mode
partner = mode == "partner" and user is not None
admin = mode == "admin" and user is not None and user["role"] == "admin"
todo = {}
if admin:
    try:
        todo = common.api("GET", "/admin/stats")
    except common.ApiError:
        pass  # the page itself will say what is wrong
    user, mode = st.session_state.user, st.session_state.mode  # an expired sign-in signs out
    admin = user is not None

TRAVELLER = [
    ("home", "Home", ":material/home:"),
    ("chat", "Yatra Mitra", ":material/forum:"),
    ("explore", "Explore", ":material/map:"),
    ("planner", "Planner", ":material/event_note:"),
    ("transport", "Transport", ":material/directions_bus:"),
    ("guides", "Guides", ":material/hiking:"),
    ("trips", "My trips", ":material/luggage:"),
]
ADMIN = [
    ("admin_dashboard", "Dashboard", ":material/dashboard:"),
    ("admin_approvals", "Approvals", ":material/verified:"),
    ("admin_listings", "Listings", ":material/list_alt:"),
    ("admin_bookings", "Bookings", ":material/receipt_long:"),
    ("admin_users", "Users", ":material/group:"),
]
PARTNER = [
    ("partner_requests", "New requests", ":material/notifications:"),
    ("partner_trips", "Upcoming trips", ":material/event:"),
    ("partner_profile", "My profile", ":material/badge:"),
]
titles = {"partner_requests": f"New requests ({waiting})"} if waiting else {}
if todo.get("waiting"):
    titles["admin_approvals"] = f"Approvals ({todo['waiting']})"
if todo.get("reset_requests"):
    titles["admin_users"] = f"Users ({todo['reset_requests']})"
wanted = [name for name, _, _ in (ADMIN if admin else PARTNER if partner else TRAVELLER)]

# Every page is registered, so an old address never says "page not found"; only your side is listed.
pages = {name: st.Page(f"app_pages/{name}.py", title=titles.get(name, title), icon=icon, default=name == "home",
                       visibility="visible" if name in wanted else "hidden")
         for name, title, icon in TRAVELLER + PARTNER + ADMIN}
page = st.navigation(list(pages.values()), position="top" if mode else "hidden")

st.logo(art.logo(), size="large")
if mode:
    with st.sidebar:
        common.account_panel()
        if partner:
            common.watch_requests(waiting)
        legal.links("side")

try:
    common.areas()
except Exception:  # the API is not running yet
    st.error("The server is not reachable. Start the app with `python run.py`, then refresh.",
             icon=":material/cloud_off:")
    st.stop()

common.show_flash()
if partner:
    if waiting > st.session_state.get("waiting", waiting):
        st.toast("You have a new request.", icon=":material/notifications:")
    st.session_state.waiting = waiting
if not mode:
    welcome.show()
    legal.links("front")
    st.stop()
if page not in [pages[name] for name in wanted]:  # e.g. just switched sides
    st.switch_page(pages[wanted[0]])
page.run()
if st.session_state.pop("to_top", False):  # just came in, and no photo banner has used this yet
    common.scroll_to_top()
