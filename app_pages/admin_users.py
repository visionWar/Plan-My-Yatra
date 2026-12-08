import streamlit as st

from ui import common

st.title("Users", anchor=False)


def reset(number: int) -> None:
    try:
        st.session_state.temporary = common.api("POST", f"/admin/users/{number}/reset")
    except common.ApiError as error:
        st.session_state.partner_error = str(error)


common.show_partner_error()
if made := st.session_state.get("temporary"):
    with st.container(border=True):
        st.markdown(f":material/key: Temporary password for **{made['username']}**. Tell it to them on the call.")
        st.code(made["temporary"], language=None)
        st.button("Done, hide it", on_click=st.session_state.pop, args=("temporary", None))

search = st.text_input("Search by username or name").strip().lower()
try:
    people = common.api("GET", "/admin/users")
except common.ApiError as error:
    st.error(str(error))
    st.stop()
for person in people:
    if search not in f"{person['username']} {person['name']}".lower():
        continue
    with st.container(border=True):
        kind = "Admin" if person["role"] == "admin" else person["account_type"].title()
        if person["role"] == "guide" and person["account_type"] == "tourist":
            kind = "Guide or driver"  # registered before accounts said what they are
        st.markdown(f"**{person['username']}** · {person['name'] or 'no name yet'} · {kind}")
        extra = [person["gender"], f"age {person['age']}" if person["age"] else ""]
        st.caption(" · ".join(x for x in [person["phone"] or "no phone", person["email"], *extra] if x))
        if person["wants_reset"]:
            st.warning("Forgot their password. Call the phone number above before you reset it."
                       if person["phone"] else
                       "Forgot their password, but has no phone saved. Be sure it is really them.",
                       icon=":material/lock_reset:")
        if person["role"] != "admin":
            with st.popover("Reset password", icon=":material/lock_reset:"):
                st.write("They are signed out everywhere and get a temporary password. "
                         "Do this only when you are sure who is asking.")
                st.button("Yes, reset it", key=f"reset_{person['id']}", type="primary",
                          on_click=reset, args=(person["id"],))
