from datetime import date

import streamlit as st

from ui import common, photos

names = common.areas()
trip = st.session_state.trip

photos.banner("Getting around", "Local taxis and jeeps, and official bus, train and air links.", "Joshimath")
view = st.segmented_control("Transport", ["Hire a vehicle", "Bus, train and air"],
                            default="Hire a vehicle", label_visibility="collapsed")

if view == "Bus, train and air":
    st.info("These tickets are sold only on their own sites, so this app cannot book them. "
            "Open the site and enter your journey there.", icon=":material/open_in_new:")
    try:
        links = common.api("GET", "/links")["links"]
    except common.ApiError as error:
        st.error(str(error))
        st.stop()
    for link in links:
        if link["topic"] in ("bus", "train", "helicopter", "registration"):
            with st.container(border=True):
                st.markdown(f"**{link['name']}**  \n{link['note']}")
                st.link_button("Open site", link["url"], icon=":material/open_in_new:")

else:
    a, b, c = st.columns([3, 2, 2])
    city = a.selectbox("Ride starts at", names, index=None, placeholder="Type a town or village")
    day = b.date_input("Date", value=max(trip["travel_date"], date.today()), min_value=date.today(), format="DD/MM/YYYY")
    travellers = c.number_input("Travellers", 1, 30, trip["travellers"])
    drop = st.text_input("Going to", max_chars=80, placeholder="Kedarnath road, Ghuttu, Dehradun airport...")
    if not city:
        st.info("Choose where the ride starts to see vehicles there.", icon=":material/location_on:")
        st.stop()
    try:
        vehicles = common.api("GET", "/vehicles", params={
            "city": city, "travel_date": day.isoformat(), "travellers": travellers})
    except common.ApiError as error:
        st.error(str(error))
        st.stop()
    if not vehicles:
        st.info("No approved vehicle here yet for that date and group size. Try another town or date.", icon=":material/no_transfer:")
    for vehicle in vehicles:
        with st.container(border=True):
            info, price = st.columns([4, 1], vertical_alignment="center")
            info.markdown(f":material/local_taxi: **{vehicle['vehicle_type']}** · {vehicle['owner_name']} · "
                          f"{vehicle['seats']} seats · :material/star: {vehicle['rating'] or 'New'}")
            if vehicle["routes"]:
                info.caption(f"Usually drives: {vehicle['routes']}")
            if vehicle.get("phone"):
                info.markdown(f":material/call: {vehicle['phone']} · {vehicle['number_plate']}")
            price.markdown(f"**₹{vehicle['rate_per_day_inr']:,}** a day")
            if price.button("Request", key=f"ride_{vehicle['id']}", type="primary", width="stretch"):
                if not drop.strip():
                    st.warning("Say where you are going first.")
                else:
                    common.confirm_booking(f"V:{vehicle['id']}", day, travellers, city, drop)
