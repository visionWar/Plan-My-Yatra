import pandas as pd
import streamlit as st

from ui import common, photos

CATEGORIES = {
    "": "Everything", "char-dham": "Char Dham", "panch-kedar": "Panch Kedar", "panch-badri": "Badri temples",
    "temple": "Temples and shrines", "prayag": "Prayags", "town": "Towns and hill stations",
    "nature": "Treks, lakes and parks", "culture": "Regions and culture",
}

st.session_state.setdefault("ex_query", "")
st.session_state.setdefault("ex_view", "Places")

photos.banner("Explore Uttarakhand", "Places, villages, weather and official booking.", "Valley of Flowers National Park")
view = st.segmented_control("Show", ["Places", "Villages", "Weather and travel", "Official booking"], key="ex_view",
                            label_visibility="collapsed")

try:
    if view == "Villages":
        left, right = st.columns([3, 2])
        name = left.text_input("Village name", value=st.session_state.ex_query, placeholder="Mana")
        district = right.selectbox("District", ["Any", *common.api("GET", "/districts")])
        if not name and district == "Any":
            st.info("Type a name or choose a district.", icon=":material/search:")
            st.stop()
        found = common.api("GET", "/villages", params={
            "name": name, "district": "" if district == "Any" else district, "limit": 500})
        if not found:
            st.warning("No village by that name in OpenStreetMap. Try a shorter spelling.")
            st.stop()
        frame = pd.DataFrame(found)
        st.caption(f"Showing {len(frame)} places. The list comes from OpenStreetMap and is not complete.")
        st.map(frame, latitude="lat", longitude="lon", size=300, color="#1F6F5C")
        st.dataframe(frame[["name", "hindi", "district", "kind", "map"]], width="stretch", hide_index=True,
                     column_config={"name": "Name", "hindi": "Hindi", "district": "District", "kind": "Type",
                                    "map": st.column_config.LinkColumn("Map", display_text="Open")})

    elif view == "Weather and travel":
        left, right = st.columns([3, 2])
        names = common.areas()
        place = left.selectbox("Town or village", names, index=None, placeholder="Choose a town or village")
        district = right.selectbox("District (if the name is shared)", ["Any", *common.api("GET", "/districts")])
        if not place:
            st.info("Choose a town or village to see its weather, road and stays.", icon=":material/location_on:")
            st.stop()
        spot = {"name": place, "district": "" if district == "Any" else district}

        st.subheader("Weather", anchor=False)
        try:
            report = common.api("GET", "/weather", params=spot)
        except common.ApiError as error:
            st.warning(str(error))
        else:
            now = report["now"]
            st.metric(f"{report['place']} now · {report['district']}", f"{now['temperature_c']} °C", now["sky"],
                      delta_color="off", delta_arrow="off")
            st.dataframe(pd.DataFrame(report["days"]), width="stretch", hide_index=True, column_config={
                "date": "Date", "sky": "Sky", "max_c": "High °C", "min_c": "Low °C",
                "rain_chance_percent": "Rain chance %", "snow_cm": "Snow cm"})
            st.caption("[Weather data by Open-Meteo.com](https://open-meteo.com/). A forecast, not a road report.")

        st.subheader("Road and stays", anchor=False)
        if not common.api("GET", "/health")["maps"]:
            st.info("Add `GEOAPIFY_API_KEY` to the `.env` file and restart to see driving times and "
                    "places to stay.", icon=":material/key:")
            st.stop()
        credit = "[Powered by Geoapify](https://www.geoapify.com/) · © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)"
        with st.form("route", border=False, enter_to_submit=False):
            origin = st.text_input("Driving from", st.session_state.trip["origin"], max_chars=60,
                                   placeholder="Where are you starting from?")
            wanted = st.form_submit_button("Get driving time", icon=":material/directions_car:")
        if wanted and (origin or "").strip():
            way = common.api("GET", "/route", params={"origin": origin, "destination": place})
            st.markdown(f"**{way['km']} km**, at least **{way['minimum_hours']} hours** · [Directions]({way['map']})")
            st.text(f"From {way['origin']} to {way['destination']}")
            st.caption(f"{way['note']} {credit}")
        if st.button("Show places to stay nearby", icon=":material/hotel:"):
            found = common.api("GET", "/stays", params=spot)
            if not found["stays"]:
                st.info("The map lists no stays within 30 km. There may still be some: ask locally.")
            elif found["within_km"] > 10:
                st.info(f"Nothing is mapped within 10 km, so these are within {found['within_km']} km.")
            for stay in found["stays"]:
                with st.container(border=True):
                    away = f"{stay['km']} km away in a straight line" if stay["km"] is not None else ""
                    st.text("\n".join(x for x in (stay["name"], away, stay["address"]) if x))
                    with st.container(horizontal=True):
                        if stay["phone"]:
                            st.text(stay["phone"])
                        if stay["website"]:
                            st.link_button("Website", stay["website"])
                        st.link_button("Map", stay["map"], icon=":material/map:")
            st.caption(f"{credit}. Contact the property to book.")

    elif view == "Official booking":
        official = common.api("GET", "/links")
        st.write("Buses, trains, helicopters and government rest houses are booked on their own official sites.")
        for link in official["links"]:
            with st.container(border=True):
                st.markdown(f"**{link['name']}**  \n{link['note']}")
                st.link_button("Open site", link["url"], icon=":material/open_in_new:")

    else:
        left, right = st.columns([3, 2])
        query = left.text_input("Search places", value=st.session_state.ex_query, max_chars=500,
                                placeholder="Jageshwar, glacier, Mana...").strip()
        category = right.selectbox("Type", list(CATEGORIES), format_func=CATEGORIES.get)
        if query:
            found = common.api("GET", "/search", params={"query": query, "category": category})
            places, villages = found["places"], found["villages"]
        else:
            places, villages = common.api("GET", "/places", params={"category": category, "limit": 12}), []
        if villages:
            with st.container(border=True):
                st.markdown(":material/holiday_village: **Villages and towns with this name**")
                for village in villages:
                    st.markdown(f"{village['name']} · {village['district']} · [Map]({village['map']})")
        if query and not places and not villages:
            common.offer_chat(query, key="explore_ask")
        elif villages and not places:
            st.info("There is no article about this one yet, only where it is.", icon=":material/info:")
        for number, place in enumerate(places):
            title = place["name"] + (f" · {place['district']}" if place["district"] else "")
            with st.expander(title, expanded=number == 0 and bool(query), icon=":material/location_on:"):
                if place.get("season"):
                    st.warning(place["season"], icon=":material/event_busy:")
                if place.get("photo"):
                    photos.picture(place, f"Photo of {place['name']}", height=280)
                st.text(place["about"])
                with st.container(horizontal=True):
                    st.link_button("Source: Wikipedia", place["url"], icon=":material/menu_book:")
                    if place["map"]:
                        st.link_button("Map", place["map"], icon=":material/map:")
except common.ApiError as error:
    st.error(str(error))
