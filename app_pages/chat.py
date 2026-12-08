import streamlit as st

from ui import common

SUGGESTIONS = {
    ":material/hiking: I need a local guide": "I need a local guide. Please show me your guides.",
    ":material/local_taxi: I need a taxi": "I need a taxi. Please show me your vehicles.",
    ":material/temple_hindu: Is Kedarnath open now?": "Is Kedarnath open now? Where is it worshipped in winter?",
    ":material/landscape: Tell me about Auli": "Tell me about Auli",
    ":material/holiday_village: Find a village": "Where is Mana village?",
    ":material/translate: Hinglish try karo": "Bhai Tungnath ke baare mein batao",
}

title, button = st.columns([5, 1], vertical_alignment="center")
title.title("Yatra Mitra", anchor=False)
button.button("New chat", icon=":material/edit_square:", on_click=common.new_chat, width="stretch")


def show_steps(steps: list[str]) -> None:
    if steps:
        with st.status("Looked it up", type="compact", state="complete"):
            for step in steps:
                with st.status(step, type="step", state="complete"):
                    pass


def show_options(options: list[dict], turn: int) -> None:
    """One card per guide or vehicle with a big button, so nobody has to type to book."""
    for option in options[:5]:
        ride = option["option_id"].startswith("V:")
        with st.container(border=True):
            if ride:
                name = option["owner_name"]
                st.markdown(f":material/local_taxi: **{option['vehicle_type']}** · {name} · {option['city']}")
                st.text(f"{option['seats']} seats\n₹{option['rate_per_day_inr']:,} a day")
            else:
                name = option["name"]
                st.markdown(f":material/hiking: **{name}** · {option['city']}")
                st.text(f"Speaks {option['languages'].replace(',', ', ')}\n₹{option['rate_per_day_inr']:,} a day")
            if st.button(f"Book {name}", key=f"book_{turn}_{option['option_id']}", type="primary",
                         icon=":material/event_available:", width="stretch"):
                common.book_from_chat(option)
    if len(options) > 5:
        st.caption("There are more on the Guides and Transport pages.")


def answer_pending(approve: bool) -> None:
    phone = (st.session_state.get("chat_phone") or "").strip() if approve else ""
    try:
        result = common.api("POST", "/chat/confirm", json={"session_id": st.session_state.chat_id,
                                                           "approve": approve, "phone": phone})
    except common.ApiError as error:
        st.session_state.chat.append({"role": "assistant", "content": str(error)})
    else:
        st.session_state.chat.append({"role": "user", "content": "Yes, confirm" if approve else "Not now"})
        st.session_state.chat.append({"role": "assistant", "content": result["reply"]})
        if phone:
            st.session_state.user["phone"] = phone
        st.session_state.pending = result.get("pending")


prompt = st.chat_input("Ask about any temple, town, village or trek in Uttarakhand", submit_mode="disable")
# A question carried over from a search box that found nothing.
prompt = prompt or st.session_state.pop("ask_chat", None)

if not st.session_state.chat:
    with st.chat_message("assistant", avatar=":material/travel_explore:"):
        st.markdown("Namaste! Ask me about Uttarakhand's dhams, temples, towns, villages and treks. "
                    "I answer from named sources and tell you when I don't know.")
    picked = st.empty()
    choice = picked.pills("Try asking", list(SUGGESTIONS), label_visibility="collapsed",
                          key=f"suggest_{st.session_state.chat_id}")
    if choice and not prompt:
        prompt = SUGGESTIONS[choice]
    if prompt:
        picked.empty()

for turn, message in enumerate(st.session_state.chat):
    avatar = ":material/travel_explore:" if message["role"] == "assistant" else ":material/person:"
    with st.chat_message(message["role"], avatar=avatar):
        show_steps(message.get("steps", []))
        st.markdown(message["content"])
        show_options(message.get("options", []), turn)

if prompt:
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(prompt)
    st.session_state.chat.append({"role": "user", "content": prompt})
    with st.chat_message("assistant", avatar=":material/travel_explore:"):
        try:
            with st.spinner("Looking it up..."):
                result = common.api("POST", "/chat", json={"session_id": st.session_state.chat_id, "message": prompt})
        except common.ApiError as error:
            st.error(str(error))
            st.session_state.chat.append({"role": "assistant", "content": str(error)})
        else:
            st.session_state.chat.append({"role": "assistant", "content": result["reply"], "steps": result["steps"],
                                          "options": result.get("options", [])})
            st.session_state.pending = result["pending"]
            st.session_state.pending_action = result.get("pending_action")
            st.rerun()

if st.session_state.pending:
    with st.container(border=True):
        st.markdown(f":material/pending_actions: **Waiting for your yes**\n\n{st.session_state.pending}")
        if st.session_state.user and st.session_state.get("pending_action") != "cancel":
            common.phone_input("chat_phone")
        with st.container(horizontal=True):
            st.button("Confirm", type="primary", icon=":material/check:", on_click=answer_pending, args=(True,))
            st.button("Not now", icon=":material/close:", on_click=answer_pending, args=(False,))

if not st.session_state.user:
    st.caption("You can browse as a guest. To book a guide or a ride, press Book and sign in there.")
