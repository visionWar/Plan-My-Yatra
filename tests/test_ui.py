"""Runs the Planner page headlessly with a stand-in for the API, so widget clashes are caught."""

from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from ui import common


@pytest.fixture(autouse=True)
def fake_api(monkeypatch):
    monkeypatch.setattr(common, "areas", lambda: ["Rishikesh", "Auli"])
    monkeypatch.setattr(common, "api", lambda method, path, **kw: [] if path == "/gallery" else {"text": "[ ] Warm jacket"})


@pytest.mark.parametrize("view,button", [("Itinerary", "Plan my days"), ("Packing list", "Make my list")])
def test_planner_buttons(view, button):
    page = AppTest.from_file("../app_pages/planner.py", default_timeout=30)
    page.session_state["trip"] = {"origin": "Delhi", "destination": "Auli", "travel_date": date.today(), "travellers": 2}
    page.run()
    page.segmented_control[0].set_value(view).run()
    next(b for b in page.button if b.label == button).click().run()
    assert not page.exception


@pytest.mark.parametrize("view,button", [("Itinerary", "Plan my days"), ("Packing list", "Make my list")])
def test_planner_asks_for_a_destination_first(view, button):
    page = AppTest.from_file("../app_pages/planner.py", default_timeout=30)
    page.session_state["trip"] = {"origin": "", "destination": "", "travel_date": date.today(), "travellers": 2}
    page.run()
    page.segmented_control[0].set_value(view).run()
    assert next(s for s in page.selectbox if s.label == "Destination").value is None
    next(b for b in page.button if b.label == button).click().run()
    assert not page.exception
    assert [w.value for w in page.warning] == ["Please choose your destination."]


def test_home_search_with_no_match_offers_the_chatbot(monkeypatch):
    def api(method, path, **kw):
        if path == "/search":
            return {"places": [], "villages": []}
        return [] if path == "/gallery" else {"season": "Closed in winter."}

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../streamlit_app.py", default_timeout=30)  # Home needs the other pages to exist
    page.session_state["mode"] = "traveller"
    page.run()
    page.text_input[0].set_value("best honeymoon destination")
    next(b for b in page.button if b.label == "Search Uttarakhand").click().run()
    assert not page.exception
    assert any("Yatra Mitra" in info.value for info in page.info)
    assert any(b.label == "Yes, ask Yatra Mitra" for b in page.button)


GUIDE = {"option_id": "G:7", "name": "Asha", "city": "Auli", "languages": "Hindi", "rate_per_day_inr": 1500}
RIDE = {"option_id": "V:3", "owner_name": "Ravi", "vehicle_type": "Taxi car", "seats": 4, "city": "Auli",
        "rate_per_day_inr": 3000}


@pytest.mark.parametrize("option,name,drop", [(GUIDE, "Asha", ""), (RIDE, "Ravi", "Joshimath")])
def test_chat_card_books_after_signing_in_on_the_spot(monkeypatch, option, name, drop):
    sent = []

    def api(method, path, **kw):
        if path == "/auth/register":
            return {"token": "t", "username": "dadaji", "role": "traveller"}
        if path == "/bookings":
            sent.append(kw["json"])
            return {"reference": "YM-1"}
        return []

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../app_pages/chat.py", default_timeout=30)
    for key, value in {"user": None, "token": None, "chat_id": "abcdefgh", "pending": None,
                       "chat": [{"role": "assistant", "content": "Press Book.", "options": [option]}],
                       "trip": {"origin": "", "destination": "", "travel_date": date.today(), "travellers": 2}}.items():
        page.session_state[key] = value

    def press(label):
        # A test rerun is a whole page, so the card has to be pressed again to keep the window open.
        if label != f"Book {name}":
            next(b for b in page.button if b.label == f"Book {name}").click()
        next(b for b in page.button if b.label == label).click().run()
        assert not page.exception

    page.run()
    press(f"Book {name}")
    page.text_input(key="book_new_username").set_value("dadaji")
    page.text_input(key="book_new_password").set_value("test-pass-123")
    press("Create my account")
    assert page.session_state["user"]["username"] == "dadaji" and len(page.session_state["chat"]) == 1
    if drop:
        next(t for t in page.text_input if t.label == "Going to").set_value(drop)
    page.text_input(key="book_phone").set_value("9444444444")
    press("Send request")
    assert sent == [{"option_id": option["option_id"], "travel_date": date.today().isoformat(), "travellers": 2,
                     "pickup": "Auli" if drop else "", "drop": drop, "phone": "9444444444"}]


def test_guide_registration_uses_pick_lists_with_others(monkeypatch):
    sent = []

    def api(method, path, **kw):
        if path == "/guides" and method == "POST":
            sent.append(kw["json"])
        if path == "/partner/listings":
            mine = {"id": 1, "name": "Ram", "city": "Auli", "verified": False, "available": True,
                    "rate_per_day_inr": 1500, "phone": "9000000000"}
            return {"guide": mine if sent else None, "vehicles": []}
        return []

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../app_pages/partner_profile.py", default_timeout=30)
    page.session_state["door"] = "guide"
    page.session_state["user"] = {"username": "ram", "role": "tourist"}
    page.session_state["trip"] = {"origin": "", "destination": "", "travel_date": date.today(), "travellers": 2}
    page.run()
    assert [m.label for m in page.multiselect] == ["Languages you speak", "Your specialities"]
    page.multiselect[0].set_value(["English", "Hindi", "Others"])
    page.multiselect[1].set_value(["trekking"]).run()
    next(m for m in page.multiselect if m.label == "Your other languages").set_value(["Bhotiya"])
    next(b for b in page.button if b.label == "Register").click().run()
    assert not page.exception
    assert sent[0]["languages"] == "English,Hindi,Bhotiya" and sent[0]["specialities"] == "trekking"
    # One click: the form is gone and the page says it is registered.
    assert "Registered: Ram" in page.success[0].value
    assert not page.multiselect and not [b for b in page.button if b.label == "Register"]


def test_vehicle_listing_takes_one_click(monkeypatch):
    sent = []

    def api(method, path, **kw):
        if path == "/vehicles" and method == "POST":
            sent.append(kw["json"])
        if path == "/partner/listings":
            return {"guide": None, "vehicles": [{
                "id": 1, "vehicle_type": "Taxi car", "number_plate": "UK07TA1234", "city": "Auli", "verified": False,
                "available": True, "rate_per_day_inr": 3000, "phone": "9000000000"}] * len(sent)}
        return []

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../app_pages/partner_profile.py", default_timeout=30)
    page.session_state["door"] = "vehicle"
    page.session_state["user"] = {"username": "ravi", "role": "tourist"}
    page.session_state["trip"] = {"origin": "", "destination": "", "travel_date": date.today(), "travellers": 2}
    page.run()
    page.multiselect[0].set_value(["Char Dham", "Others"]).run()
    next(m for m in page.multiselect if m.label == "Your other routes").set_value(["Ghuttu"])
    next(b for b in page.button if b.label == "List my vehicle").click().run()
    assert not page.exception
    assert len(sent) == 1 and sent[0]["routes"] == "Char Dham, Ghuttu"
    assert "Registered: Taxi car" in page.success[0].value
    assert [b.label for b in page.button] == ["Save changes", "List another vehicle"]


STATS = {"waiting": 2, "reset_requests": 0, "accounts": 3, "tourists": 1, "guides": 1, "vehicles": 1,
         "paused": 0, "bookings": {"requested": 1}, "towns": {"Auli": {"Guides": 1, "Drivers": 1}},
         "people": {"Tourists": 1, "Admins": 1}, "database": "sqlite",
         "latest": [{"title": "Guide Asha in Auli", "status": "requested", "travel_date": "2000-01-01",
                     "tourist": "ram"}]}


def front_door(monkeypatch, role):
    def api(method, path, **kw):
        if path.startswith("/auth/"):
            return {"token": "t", "username": "ram", "role": role}
        if path == "/partner/listings":
            return {"guide": None, "vehicles": []}
        if path == "/admin/stats":
            return STATS
        if path == "/account/details":
            return {"name": "Ram", "age": 30, "gender": "Male", "phone": "9000000000", "email": "ram@example.com"}
        return {"season": "Closed in winter."} if path == "/links" else []

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../streamlit_app.py", default_timeout=30)
    page.run()
    return page


def enter(page, door):
    next(b for b in page.button if b.label == door).click().run()
    page.text_input(key="gate_username").set_value("ram")
    page.text_input(key="gate_password").set_value("test-pass-123")
    next(b for b in page.button if b.label == "Sign in").click().run()
    assert not page.exception
    return [t.value for t in page.title]


FRONT_DOOR = ["I'm a traveller", "I'm a local guide", "I'm a driver", "Privacy", "Photo credits"]


def labels(page):
    return [b.label for b in page.button]


def test_front_door_shows_nothing_else(monkeypatch):
    page = front_door(monkeypatch, "tourist")
    assert labels(page) == FRONT_DOOR
    assert not page.text_input


def test_a_guest_can_look_around(monkeypatch):
    page = front_door(monkeypatch, "tourist")
    next(b for b in page.button if b.label == "I'm a traveller").click().run()
    next(b for b in page.button if b.label.startswith("Look around")).click().run()
    assert not page.exception and "Search Uttarakhand" in labels(page)


def test_traveller_gets_the_traveller_app(monkeypatch):
    page = front_door(monkeypatch, "tourist")
    enter(page, "I'm a traveller")
    assert "Search Uttarakhand" in labels(page) and "Switch to travelling" not in labels(page)


@pytest.mark.parametrize("role,door,title", [
    ("guide", "I'm a traveller", "New requests"),       # a registered partner always lands in the portal
    ("tourist", "I'm a local guide", "My profile"),     # a new one is taken to registration
    ("tourist", "I'm a driver", "My profile"),
    ("admin", "I'm a traveller", None),     # the admin's dashboard has its own header, not a title
    ("admin", "I'm a driver", None),
])
def test_partners_get_their_own_portal(monkeypatch, role, door, title):
    page = front_door(monkeypatch, role)
    assert enter(page, door) == ([title] if title else [])
    if role == "admin":
        assert "Review listings" in labels(page) and "All bookings" in labels(page)
    assert "Search Uttarakhand" not in labels(page)
    next(b for b in page.button if b.label == "Switch to travelling").click().run()
    assert not page.exception and "Search Uttarakhand" in labels(page)
    next(b for b in page.button if b.label == "Sign out").click().run()
    assert labels(page) == FRONT_DOOR


def test_only_unanswered_future_requests_are_counted(monkeypatch):
    today = date.today().isoformat()
    items = [{"status": "requested", "travel_date": today}, {"status": "requested", "travel_date": "2000-01-01"},
             {"status": "accepted", "travel_date": today}]
    monkeypatch.setattr(common, "api", lambda *a, **kw: items)
    assert common.new_requests() == 1


@pytest.mark.parametrize("name", ["guides", "transport"])
def test_travellers_are_not_offered_registration(name):
    page = AppTest.from_file(f"../app_pages/{name}.py", default_timeout=30)
    page.session_state["user"] = {"username": "ram", "role": "tourist"}
    page.session_state["trip"] = {"origin": "", "destination": "", "travel_date": date.today(), "travellers": 2}
    page.run()
    offered = [option for control in page.segmented_control for option in control.options]
    assert not page.exception and not [o for o in offered if "guide" in o.lower() and "Become" in o or "List your" in o]
    assert not [b for b in page.button if b.label in ("Register", "List my vehicle")]


def test_account_settings_show_one_task_at_a_time(monkeypatch):
    page = front_door(monkeypatch, "tourist")
    enter(page, "I'm a traveller")
    boxes = lambda: [t.label for t in page.sidebar.text_input]
    assert boxes() == []
    for choice, expected in [("Change my details", ["Your name", "Phone number", "Email"]),
                             ("Change username", ["New username", "Current password"]),
                             ("Change password", ["Current password", "New password", "New password again"])]:
        page.radio(key="setting").set_value(choice).run()
        assert not page.exception and boxes() == expected


def test_a_partner_can_pause_and_change_the_price(monkeypatch):
    sent = []
    mine = {"id": 4, "name": "Ram", "city": "Auli", "verified": True, "available": True,
            "rate_per_day_inr": 1500, "phone": "9000000000"}

    def api(method, path, **kw):
        if method == "POST":
            sent.append((path, kw["json"]))
            mine.update(kw["json"])
        return {"guide": mine, "vehicles": []}

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../app_pages/partner_profile.py", default_timeout=30)
    page.session_state["door"] = None
    page.session_state["user"] = {"username": "ram", "role": "guide"}
    page.run()
    page.toggle[0].set_value(False).run()
    assert sent[-1] == ("/partner/listings/guides/4", {"available": False}) and page.warning
    assert not [s for s in page.success if "can see it" in s.value]
    page.number_input(key="rate_guides_4").set_value(2000)
    next(b for b in page.button if b.label == "Save changes").click().run()
    assert not page.exception
    assert sent[-1] == ("/partner/listings/guides/4", {"rate_per_day_inr": 2000, "phone": "9000000000"})


def test_home_shows_every_section_of_places(monkeypatch):
    page = front_door(monkeypatch, "tourist")
    enter(page, "I'm a traveller")
    assert labels(page).count("Open") == 36


def test_a_guest_can_sign_in_inside_the_request_window(monkeypatch):
    def api(method, path, **kw):
        if path == "/areas":
            return []
        if path == "/auth/register":
            return {"token": "t", "username": "dadaji", "role": "tourist"}
        if path == "/quote":
            return {"title": "Guide Asha in Auli", "details": "", "travel_date": date.today().isoformat(),
                    "travellers": 1, "amount": 1500}
        return []

    monkeypatch.setattr(common, "api", api)

    def window():
        from datetime import date

        import streamlit as st

        from ui import common

        common.init_state()
        common.confirm_booking("G:1", date.today())

    page = AppTest.from_function(window, default_timeout=30)
    page.run()
    page.text_input(key="confirm_new_username").set_value("dadaji")
    page.text_input(key="confirm_new_password").set_value("test-pass-123")
    next(b for b in page.button if b.label == "Create my account").click().run()
    assert not page.exception and any(b.label == "Send request" for b in page.button)


def test_choosing_a_door_jumps_to_sign_in(monkeypatch):
    page = front_door(monkeypatch, "tourist")
    jumps = lambda: page.session_state["jumps"] if "jumps" in page.session_state else 0
    for count, door in enumerate(["I'm a traveller", "I'm a local guide", "I'm a driver"], start=1):
        next(b for b in page.button if b.label == door).click().run()
        assert not page.exception and jumps() == count


@pytest.mark.parametrize("door,kind,title", [("I'm a traveller", "tourist", None),
                                             ("I'm a local guide", "guide", "My profile"),
                                             ("I'm a driver", "driver", "My profile")])
def test_sign_up_asks_for_details_and_goes_to_the_right_side(monkeypatch, door, kind, title):
    sent = []

    def api(method, path, **kw):
        if path == "/auth/register":
            sent.append(kw["json"])
            return {"token": "t", "username": "ram", "role": "tourist", "account_type": kind, "name": "Ram Singh"}
        if path == "/partner/listings":
            return {"guide": None, "vehicles": []}
        return {"season": "Closed in winter."} if path == "/links" else []

    monkeypatch.setattr(common, "api", api)
    page = AppTest.from_file("../streamlit_app.py", default_timeout=30)
    page.run()
    next(b for b in page.button if b.label == door).click().run()
    page.text_input(key="gate_new_name").set_value("Ram Singh")
    page.number_input(key="gate_new_age").set_value(40)
    page.selectbox(key="gate_new_gender").set_value("Male")
    page.text_input(key="gate_new_phone").set_value("9000000000")
    page.text_input(key="gate_new_email").set_value("ram@example.com")
    page.text_input(key="gate_new_username").set_value("ram")
    page.text_input(key="gate_new_password").set_value("test-pass-123")
    next(b for b in page.button if b.label == "Create my account").click().run()
    assert not page.exception
    assert sent == [{"name": "Ram Singh", "age": 40, "gender": "Male", "phone": "9000000000",
                     "email": "ram@example.com", "account_type": kind, "username": "ram", "password": "test-pass-123"}]
    if title:
        assert [t.value for t in page.title] == [title]
    else:
        assert "Search Uttarakhand" in labels(page)


@pytest.mark.parametrize("role,door", [("admin", "I'm a traveller"), ("guide", "I'm a local guide"),
                                       ("tourist", "I'm a traveller")])
def test_every_side_starts_at_the_top_after_signing_in(monkeypatch, role, door):
    page = front_door(monkeypatch, role)
    enter(page, door)
    assert "to_top" not in page.session_state  # used up: by the photo banner, or by the app itself


# The dashboard links to the other pages, so it is covered by test_partners_get_their_own_portal.
@pytest.mark.parametrize("name", ["approvals", "listings", "bookings", "users"])
def test_every_admin_page_draws(monkeypatch, name):
    person = {"id": 2, "username": "ram", "name": "Ram", "role": "tourist", "account_type": "tourist",
              "gender": "Male", "age": 30, "phone": "9000000000", "email": "ram@example.com", "wants_reset": True}
    guide = {"id": 1, "name": "Asha", "city": "Auli", "languages": "Hindi", "specialities": "trekking",
             "rate_per_day_inr": 1500, "phone": "9000000000", "available": False}
    booking = {"title": "Guide Asha in Auli", "travel_date": "2000-01-01", "travellers": 2, "amount": 1500,
               "details": "", "tourist": "ram", "phone": "9000000000", "partner_phone": "9000000001",
               "reference": "PMY-1", "status": "requested"}
    answers = {"/admin/stats": STATS,
               "/admin/guides": [guide], "/admin/vehicles": [], "/admin/bookings": [booking],
               "/admin/users": [person], "/admin/users/2/reset": {"username": "ram", "temporary": "abc123xyz"}}
    monkeypatch.setattr(common, "api", lambda method, path, **kw: answers[path])
    page = AppTest.from_file(f"../app_pages/admin_{name}.py", default_timeout=30)
    page.run()
    assert not page.exception and page.title
    if name == "users":
        next(b for b in page.button if b.label == "Yes, reset it").click().run()
        assert not page.exception and page.code[0].value == "abc123xyz"


def test_privacy_notice_and_photo_credits_open_from_the_front_page(monkeypatch):
    monkeypatch.setenv("CONTACT_EMAIL", "owner@example.com")
    page = front_door(monkeypatch, "tourist")
    next(b for b in page.button if b.label == "Privacy").click().run()
    shown = " ".join(m.value for m in page.markdown)
    assert not page.exception and "Gemini" in shown and "owner@example.com" in shown
    next(b for b in page.button if b.label == "Photo credits").click().run()
    shown = " ".join(m.value for m in page.markdown)
    assert not page.exception and "CC BY-SA" in shown and "Adi Kailash" in shown


def test_when_only_the_day_is_missing_it_can_be_picked_right_there(monkeypatch):
    draft = {"origin": "dehradun", "destination": "rishikesh", "travel_date": None, "travellers": 2}

    def api(method, path, **kw):
        if path == "/extract":
            return {"trip": None, "question": "Which date do you want to travel?", "draft": draft}
        return [] if path == "/gallery" else {"season": "Closed in winter."}

    monkeypatch.setattr(common, "api", api)
    monkeypatch.setattr(common, "areas", lambda: ["Dehradun", "Rishikesh"])
    page = AppTest.from_file("../streamlit_app.py", default_timeout=30)
    page.session_state["mode"] = "traveller"
    page.run()
    next(t for t in page.text_input if t.label == "Your trip").set_value("agle hafte rishikesh jana h dehradun se 2 log")
    next(b for b in page.button if b.label == "Understand my trip").click().run()
    assert "Dehradun se Rishikesh, 2 log. Kis din jaana hai?" in page.info[0].value
    plan = next(b for b in page.button if b.label == "Plan this trip")
    assert plan.disabled
    page.date_input(key="almost_day").set_value(date.today()).run()
    next(b for b in page.button if b.label == "Plan this trip").click().run()
    assert not page.exception and page.session_state["trip"]["destination"] == "Rishikesh"
    assert page.session_state["trip"]["origin"] == "Dehradun" and page.session_state["trip"]["travellers"] == 2

