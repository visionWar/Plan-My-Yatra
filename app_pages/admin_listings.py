import streamlit as st

from ui import admin, common

st.title("Listings", anchor=False)
common.show_partner_error()
town = st.text_input("Search by town or name", placeholder="Type a town or a name",icon=":material/search:").strip().lower()
try:
    found = admin.listings(approved=True)
except common.ApiError as error:
    st.error(str(error))
    st.stop()
found = [(kind, item) for kind, item in found
         if town in f"{item['city']} {item.get('name', '')} {item.get('owner_name', '')}".lower()]

groups = {"guides": [i for k, i in found if k == "guides"], "vehicles": [i for k, i in found if k == "vehicles"]}
guides_tab, drivers_tab = st.tabs([f":material/hiking: Guides ({len(groups['guides'])})",
                                   f":material/local_taxi: Drivers ({len(groups['vehicles'])})"])
for tab, kind, word in ((guides_tab, "guides", "guide"), (drivers_tab, "vehicles", "driver")):
    with tab:
        if not groups[kind]:
            st.info(f"No approved {word} matches." if town else f"No approved {word}s yet.", icon=":material/list:")
        columns = st.columns(2)
        for number, item in enumerate(groups[kind]):
            with columns[number % 2]:
                admin.listing_card(kind, item, approved=True)
