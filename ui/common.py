"""Shared UI helpers: talking to the API, signing in and the confirm-booking window."""

import os
import uuid
from datetime import date, timedelta

import requests
import streamlit as st

API_URL = os.getenv("YATRA_API_URL", "http://127.0.0.1:8000")

class ApiError(Exception):
    pass


def _visitor() -> str:
    """The visitor's address, so the API can limit each one and not the web app as a whole."""
    try:
        forwarded = st.context.headers.get("X-Forwarded-For", "")  # added by the host in front of the app
        return forwarded.split(",")[0].strip() or st.context.ip_address or "local"
    except Exception:  # no browser request, as in tests
        return "local"


def api(method: str, path: str, **kwargs):
    headers = {"X-Visitor": _visitor()}
    if token := st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.request(method, API_URL + path, headers=headers, timeout=120, **kwargs)
    except requests.RequestException:
        raise ApiError("The server is not reachable. Start the app with `python run.py`.") from None
    if response.status_code == 401 and token:
        sign_out()
    if not response.ok:
        try:
            detail = response.json()["detail"]
        except (ValueError, KeyError):
            detail = f"Server error {response.status_code}."
        raise ApiError(detail if isinstance(detail, str) else "Please check the values you entered.")
    return response.json()


@st.cache_data(ttl=600, show_spinner=False)
def areas() -> list[str]:
    """Every town and village name the app knows."""
    return requests.get(f"{API_URL}/areas", timeout=30).json()


def init_state() -> None:
    state = st.session_state
    state.setdefault("token", None)
    state.setdefault("user", None)
    state.setdefault("chat_id", uuid.uuid4().hex)
    state.setdefault("chat", [])
    state.setdefault("pending", None)
    state.setdefault("mode", None)  # None: front door, else "traveller", "partner" or "admin"
    state.setdefault("door", None)  # which door was chosen at the front
    state.setdefault("trip", {"origin": "", "destination": "",
                              "travel_date": date.today() + timedelta(days=7), "travellers": 2})


def new_chat() -> None:
    st.session_state.chat_id = uuid.uuid4().hex
    st.session_state.chat = []
    st.session_state.pending = None


def _signed_in(result: dict, keep_chat: bool = False) -> None:
    st.session_state.token = result["token"]
    st.session_state.user = {"username": result["username"], "role": result["role"], "phone": result.get("phone", ""),
                             "name": result.get("name", ""), "account_type": result.get("account_type", "tourist")}
    if not keep_chat:  # a normal sign in: send each person to their own side of the app
        new_chat()
        st.session_state.to_top = True
        partner = (result["role"] == "guide" or result.get("account_type") in ("guide", "driver")
                   or st.session_state.get("door") in ("guide", "vehicle"))
        # An admin has no door of their own: whichever they came through, they get the admin portal.
        st.session_state.mode = "admin" if result["role"] == "admin" else "partner" if partner else "traveller"


def sign_out() -> None:
    """Ends the sign-in on the server too, so the old key stops working."""
    if st.session_state.get("token"):
        try:
            api("POST", "/auth/logout")
        except ApiError:
            pass  # server not reachable: still sign out here
    st.session_state.token = None
    st.session_state.user = None
    st.session_state.mode = None  # back to the front door
    st.session_state.door = None
    new_chat()


SHARED_NOTE = "They see your number only after they accept."


def phone_input(key: str) -> str:
    # No max_chars: Streamlit would print a "0/20" counter inside the box. The server checks the length.
    return st.text_input("Your phone number", st.session_state.user.get("phone", ""), key=key, help=SHARED_NOTE)


GENDERS = ["Female", "Male", "Other", "Prefer not to say"]
ACCOUNT_TYPES = {"tourist": "Tourist", "guide": "Guide", "driver": "Driver"}
# what they said they are -> the door that matches it
DOOR_OF = {"tourist": "traveller", "guide": "guide", "driver": "vehicle"}


def detail_inputs(prefix: str, now: dict | None = None) -> dict:
    """The boxes for name, age, gender, phone and email, used to sign up and to change them later."""
    now = now or {}
    name = st.text_input("Your name", now.get("name", ""), key=f"{prefix}_name")
    left, right = st.columns(2)
    age = left.number_input("Age", 13, 110, now.get("age"), key=f"{prefix}_age")
    gender = right.selectbox("Gender", GENDERS, index=GENDERS.index(now["gender"]) if now.get("gender") in GENDERS else None,
                             placeholder="Choose", key=f"{prefix}_gender")
    phone = st.text_input("Phone number", now.get("phone", ""), key=f"{prefix}_phone", help=SHARED_NOTE)
    email = st.text_input("Email", now.get("email", ""), key=f"{prefix}_email")
    return {"name": name or "", "age": int(age or 0), "gender": gender or "", "phone": phone or "", "email": email or ""}


def _change_details() -> None:
    try:
        now = api("GET", "/account/details")
    except ApiError as error:
        st.error(str(error))
        return
    with st.form("change_details", border=False, enter_to_submit=False):
        typed = detail_inputs("mine", now)
        save = st.form_submit_button("Save my details", width="stretch")
    if save:
        try:
            saved = api("POST", "/account/details", json=typed)
        except ApiError as error:
            st.error(str(error))
        else:
            st.session_state.user.update(phone=saved["phone"], name=saved["name"])
            st.session_state.flash = "Your details are saved."
            st.rerun()


def _change_username() -> None:
    with st.form("change_username", border=False, clear_on_submit=True, enter_to_submit=False):
        new_name = st.text_input("New username")
        password = st.text_input("Current password", type="password", key="username_password")
        rename = st.form_submit_button("Change username", width="stretch")
    if rename:
        try:
            result = api("POST", "/account/username", json={"new_username": new_name, "current_password": password})
        except ApiError as error:
            st.error(str(error))
        else:
            st.session_state.user["username"] = result["username"]
            st.session_state.flash = f"Done. Sign in as {result['username']} from now on."
            st.rerun()


def _change_password() -> None:
    with st.form("change_password", border=False, clear_on_submit=True, enter_to_submit=False):
        current = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password", help="At least 8 characters")
        again = st.text_input("New password again", type="password")
        change = st.form_submit_button("Change password", width="stretch")
    if change:
        if new != again:
            st.error("The two new passwords do not match.")
            return
        try:
            api("POST", "/account/password", json={"current_password": current, "new_password": new})
        except ApiError as error:
            st.error(str(error))
        else:
            st.session_state.flash = "Password changed. Other devices have been signed out."
            st.rerun()


SETTINGS = {"Change my details": _change_details, "Change username": _change_username,
            "Change password": _change_password}


def account_settings() -> None:
    """A short list; only the chosen task shows its boxes."""
    with st.expander("Account settings", icon=":material/settings:"):
        chosen = st.radio("What do you want to do?", list(SETTINGS), index=None, key="setting")
        if chosen:
            st.divider()
            SETTINGS[chosen]()


def _enter(path: str, body: dict, keep_chat: bool) -> None:
    try:
        _signed_in(api("POST", path, json=body), keep_chat)
    except ApiError as error:
        st.error(str(error))
    else:
        if not keep_chat:
            st.rerun()


def auth_form(prefix: str, keep_chat: bool = False) -> None:
    """Sign in or create an account. On success the page is drawn again, unless the chat is kept."""
    sign_in_tab, sign_up_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form(f"{prefix}_auth", border=False, enter_to_submit=False):
            username = st.text_input("Enter your username", key=f"{prefix}_username")
            password = st.text_input("Enter your password", type="password", key=f"{prefix}_password")
            sign_in = st.form_submit_button("Sign in", type="primary", width="stretch")
        if sign_in:
            _enter("/auth/login", {"username": username, "password": password}, keep_chat)
        with st.expander("Forgot password?", icon=":material/lock_reset:"):
            with st.form(f"{prefix}_forgot", border=False, enter_to_submit=False):
                lost = st.text_input("Your username", key=f"{prefix}_lost")
                ask = st.form_submit_button("Ask the admin to reset it", width="stretch")
            if ask and (lost or "").strip():
                try:
                    api("POST", "/auth/forgot", json={"username": lost})
                except ApiError as error:
                    st.error(str(error))
                else:
                    st.success("Sent. If that account exists, the admin will call the phone number saved on it.")
    with sign_up_tab:
        kinds = list(ACCOUNT_TYPES)
        door = {value: key for key, value in DOOR_OF.items()}.get(st.session_state.get("door"), "tourist")
        with st.form(f"{prefix}_signup", border=False, enter_to_submit=False):
            kind = st.radio("I am a", kinds, index=kinds.index(door), format_func=ACCOUNT_TYPES.get,
                            horizontal=True, key=f"{prefix}_type")
            details = detail_inputs(f"{prefix}_new")
            new_name = st.text_input("Choose a username", key=f"{prefix}_new_username")
            new_password = st.text_input("Choose a password", type="password", key=f"{prefix}_new_password",
                                         help="At least 8 characters")
            st.caption("We use these only to run the app. See **Privacy** at the bottom of the page.")
            sign_up = st.form_submit_button("Create my account", type="primary", width="stretch")
        if sign_up:
            if not keep_chat:  # send them where their choice belongs, whichever door they used
                st.session_state.door = DOOR_OF[kind]
            _enter("/auth/register", details | {"account_type": kind, "username": new_name,
                                                 "password": new_password}, keep_chat)


def account_panel() -> None:
    """Sidebar: who is signed in, or sign in / sign up."""
    user = st.session_state.user
    if user:
        st.subheader(f"Namaste, {(user.get('name') or user['username']).split()[0].title()}", anchor=False)
        works = user["role"] == "guide" or user.get("account_type") in ("guide", "driver")
        role = "Admin" if user["role"] == "admin" else "Partner" if works else "Tourist"
        st.badge(role, icon=":material/verified_user:", color="green")
        if st.session_state.mode in ("partner", "admin"):
            st.button("Switch to travelling", icon=":material/luggage:", width="stretch",
                      on_click=st.session_state.update, kwargs={"mode": "traveller"})
        elif user["role"] == "admin":
            st.button("Back to admin", icon=":material/admin_panel_settings:", width="stretch",
                      on_click=st.session_state.update, kwargs={"mode": "admin"})
        elif works:
            st.button("Back to my work", icon=":material/work:", width="stretch",
                      on_click=st.session_state.update, kwargs={"mode": "partner"})
        account_settings()
        st.button("Sign out", icon=":material/logout:", on_click=sign_out, width="stretch")
        return
    st.subheader("Your account", anchor=False)
    st.caption("Sign in to request a guide or a vehicle.")
    with st.expander("Sign in or sign up", icon=":material/person:", expanded=True):
        auth_form("side")
    st.button("Guide or driver? Start here", icon=":material/door_front:", width="stretch",
              on_click=st.session_state.update, kwargs={"mode": None, "door": None})


@st.dialog("Book")
def book_from_chat(option: dict) -> None:
    """Booking from the chat: sign in here if needed, fill in the day, press one button."""
    ride = option["option_id"].startswith("V:")
    who = f"{option['vehicle_type']} · {option['owner_name']}" if ride else option["name"]
    st.markdown(f"**{who}** · {option['city']} · ₹{option['rate_per_day_inr']:,} a day")
    if not st.session_state.user:
        area = st.empty()
        with area.container():
            st.write("First sign in. New here? Open **Create account**.")
            auth_form("book", keep_chat=True)
        if not st.session_state.user:
            return
        area.empty()  # signed in: carry on to the booking in the same window
    trip = st.session_state.trip
    day = st.date_input("Which day?", value=max(trip["travel_date"], date.today()), min_value=date.today(),
                        format="DD/MM/YYYY")
    most = option["seats"] if ride else 9
    travellers = st.number_input("How many people?", 1, most, min(trip["travellers"], most))
    pickup = drop = ""
    if ride:
        pickup = st.text_input("Pick up from", option["city"], max_chars=80)
        drop = st.text_input("Going to", max_chars=80, placeholder="Where do you want to go?")
    phone = phone_input("book_phone")
    st.caption("This sends a request. You pay them directly. Once they accept, you see their number "
               "under My trips and they see yours.")
    if st.button("Send request", type="primary", icon=":material/send:", width="stretch"):
        if ride and not (pickup.strip() and (drop or "").strip()):
            st.warning("Please say where to pick you up and where you are going.")
            return
        try:
            booking = api("POST", "/bookings", json={
                "option_id": option["option_id"], "travel_date": day.isoformat(), "travellers": travellers,
                "pickup": pickup, "drop": drop or "", "phone": phone or ""})
        except ApiError as error:
            st.error(str(error))
            return
        st.session_state.user["phone"] = (phone or "").strip()
        st.session_state.flash = f"Request sent! Reference {booking['reference']}. See it under My trips."
        st.rerun()


@st.dialog("Check and confirm")
def confirm_booking(option_id: str, travel_date: date, travellers: int = 1,
                    pickup: str = "", drop: str = "") -> None:
    """Nothing is sent until the person presses Confirm. option_id is G:<id> or V:<id>."""
    body = {"option_id": option_id, "travel_date": travel_date.isoformat(), "travellers": travellers,
            "pickup": pickup, "drop": drop}
    try:
        quote = api("POST", "/quote", json=body)
    except ApiError as error:
        st.error(str(error))
        return
    st.markdown(f"**{quote['title']}**")
    if quote["details"]:
        st.markdown(f":material/route: {quote['details']}")
    day = date.fromisoformat(quote["travel_date"])
    st.markdown(f":material/event: {day:%A, %d %B %Y}  \n:material/group: {quote['travellers']} traveller(s)")
    st.metric("Day rate", f"₹{quote['amount']:,}")
    st.caption("This sends a request. Agree fuel, tolls and extras with them, and pay them directly.")
    if not st.session_state.user:
        area = st.empty()
        with area.container():
            st.write("First sign in. New here? Open **Create account**.")
            auth_form("confirm", keep_chat=True)
        if not st.session_state.user:
            return
        area.empty()  # signed in: carry on in the same window
    phone = phone_input("confirm_phone")
    if st.button("Send request", type="primary", icon=":material/send:", width="stretch"):
        try:
            booking = api("POST", "/bookings", json=body | {"phone": phone or ""})
        except ApiError as error:
            st.error(str(error))
            return
        st.session_state.user["phone"] = (phone or "").strip()
        st.session_state.flash = f"Request sent! Reference {booking['reference']}. See it under My trips."
        st.rerun()


def offer_chat(question: str, key: str) -> None:
    """When a search finds nothing, offer the chatbot instead of showing something unrelated."""
    st.info("I couldn't find a place or village for that. Can I connect you to **Yatra Mitra**, our chatbot? "
            "It will get your question.", icon=":material/forum:")
    if st.button("Yes, ask Yatra Mitra", type="primary", icon=":material/arrow_forward:", key=key):
        st.session_state.ask_chat = question[:500]
        st.session_state.pop("unmatched", None)
        st.switch_page("app_pages/chat.py")


def pick(label: str, options: list[str], other_label: str, show=str) -> str:
    """Each choice appears as its own tag. "Others" opens a second box to type your own."""
    chosen = st.multiselect(label, [*options, "Others"], placeholder="Choose one or more",
                            format_func=lambda value: value if value == "Others" else show(value))
    if "Others" in chosen:
        chosen += st.multiselect(other_label, [], accept_new_options=True, placeholder="Type it, then press Enter")
    typed = (value.replace(",", " ").strip() for value in chosen if value != "Others")
    return ",".join(dict.fromkeys(value for value in typed if value))


def listing_status(title: str, verified: bool, available: bool = True) -> None:
    if verified:
        seen = " Travellers can see it." if available else ""
        st.success(f"**{title}** is registered and approved.{seen}", icon=":material/verified:")
    else:
        st.success(f"**Registered: {title}.** Now waiting for an admin to approve it. "
                   "You don't need to register again.", icon=":material/check_circle:")


def act(path: str, success: str, **kwargs) -> None:
    """For partner and admin buttons."""
    try:
        api("POST", path, **kwargs)
        st.session_state.flash = success
    except ApiError as error:
        st.session_state.partner_error = str(error)


def show_partner_error() -> None:
    if error := st.session_state.pop("partner_error", None):
        st.error(error)


def status_of(booking: dict) -> str:
    """A request nobody answered before its day is over, whatever the database still says."""
    late = booking["status"] == "requested" and booking["travel_date"] < date.today().isoformat()
    return "expired" if late else booking["status"]


def request_details(item: dict) -> None:
    """One booking, as the partner needs to read it."""
    st.markdown(f"Booked by **{item['tourist'].title()}**  \n{item['title']}  \n"
                f"**{date.fromisoformat(item['travel_date']):%d %b %Y}** · {item['travellers']} traveller(s) · "
                f"₹{item['amount']:,} a day")
    if item["details"]:
        st.markdown(f":material/route: {item['details']}")
    if "phone" in item:  # only sent once the request is accepted
        st.markdown(f":material/call: {item['phone']}" if item["phone"] else
                    ":material/phone_disabled: This traveller has not added a phone number yet.")
    st.caption(f"{item['reference']} · {status_of(item).title()}")


def new_requests() -> int:
    """Requests still waiting for this partner's answer."""
    try:
        items = api("GET", "/partner/requests")
    except ApiError:
        return 0
    today = date.today().isoformat()
    return sum(x["status"] == "requested" and x["travel_date"] >= today for x in items)


@st.fragment(run_every="30s")
def watch_requests(shown: int) -> None:
    """Looks again every half minute and redraws the app when the count has changed."""
    if new_requests() != shown:
        st.rerun()


def mark(name: str) -> None:
    """An invisible spot on the page that jump_to() can scroll to."""
    st.html(f'<div class="pmy-{name}" style="scroll-margin-top:4.5rem"></div>')  # room for the top bar


def jump_to(name: str) -> None:
    """Scroll to a marked spot. The count makes each jump a new script, so the browser runs it again."""
    st.session_state.jumps = st.session_state.get("jumps", 0) + 1
    st.html(f'<script>/*{st.session_state.jumps}*/document.querySelector(".pmy-{name}")'
            f'?.scrollIntoView({{behavior:"smooth",block:"start"}})</script>', unsafe_allow_javascript=True)


def scroll_to_top() -> None:
    """For pages without a photo banner. The front door may have been left scrolled down.
    Done again shortly after, because the page can move while it is still filling in."""
    st.html('<div class="pmy-top"></div><script>{const mark = document.querySelector(".pmy-top"); '
            'const up = () => { for (let box = mark; box; box = box.parentElement) box.scrollTop = 0 }; '
            '[0, 300, 900, 1800].forEach(wait => setTimeout(up, wait))}</script>', unsafe_allow_javascript=True)


def show_flash() -> None:
    if message := st.session_state.pop("flash", None):
        st.success(message, icon=":material/celebration:")
