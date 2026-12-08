from datetime import date

import streamlit as st

from ui import common, forms, photos

names = common.areas()
trip = st.session_state.trip

photos.banner("Local guides", "Walk the hills with someone who calls them home.", "Chopta")
a, b, c, d = st.columns(4)
city = a.selectbox("Town or village", names, index=names.index(trip["destination"]) if trip["destination"] in names else None,
                   placeholder="Type to search")
day = b.date_input("Date", value=max(trip["travel_date"], date.today()), min_value=date.today(), format="DD/MM/YYYY")
language = c.selectbox("Language", ["Any", *forms.LANGUAGES, "Punjabi", "Nepali", "Bengali"])
speciality = d.selectbox("Interest", ["Any", *forms.SPECIALITIES])
if not city:
    st.info("Pick a town or village to see guides there.", icon=":material/location_on:")
    st.stop()
try:
    guides = common.api("GET", "/guides", params={
        "city": city, "travel_date": day.isoformat(),
        "language": "" if language == "Any" else language,
        "speciality": "" if speciality == "Any" else speciality})
except common.ApiError as error:
    st.error(str(error))
    st.stop()
if not guides:
    st.info("No registered guide here yet for that date. Try another town or date.", icon=":material/person_search:")
columns = st.columns(2)
for index, guide in enumerate(guides):
    with columns[index % 2].container(border=True, height="stretch"):
        st.markdown(f"### :material/hiking: {guide['name']}")
        st.markdown(f":material/star: **{guide['rating'] or 'New'}** · :green-badge[:material/verified: Verified]")
        st.text(guide["bio"])  # typed by the guide, so shown as plain text
        st.caption(f"Speaks {guide['languages'].replace(',', ', ')} · Loves {guide['specialities'].replace(',', ', ')}")
        if phone := guide.get("phone"):
            st.markdown(f":material/call: {phone}")
        if st.button(f"Request for ₹{guide['rate_per_day_inr']:,}", key=f"guide_{guide['id']}", type="primary", width="stretch"):
            common.confirm_booking(f"G:{guide['id']}", day)
