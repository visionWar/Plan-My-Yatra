"""Phase 5: the agent loop, written by hand so every step is visible."""

import json
import re
import time
from datetime import date

from google.genai import types
from pydantic import BaseModel

from . import guardrails, knowledge, observability, services, tools
from .config import load_prompt
from .db import ChatMessage, PendingAction
from .llm import LLMError, model_message, total_tokens, user_message

MAX_ROUNDS = 6
HISTORY_LIMIT = 20

YES = re.compile(r"^\s*(yes|yep|yeah|confirm(ed)?|ok(ay)? book( it)?|book it|haan( ji)?|ha+n|हाँ|हां)\s*[.!]*\s*$", re.IGNORECASE)
NO = re.compile(r"^\s*(no|nope|cancel|don'?t|nahi|nahin|नहीं)\s*[.!]*\s*$", re.IGNORECASE)


def system_prompt(ctx: tools.Context, prompt_name: str) -> str:
    who = f"signed in as {ctx.user.username}" if ctx.user else "NOT signed in"
    return (f"{load_prompt(prompt_name)}\n\nCONTEXT\nToday is {date.today():%A %Y-%m-%d}. The user is {who}."
            f"\n{knowledge.season_note(date.today())}")


def describe(name: str, args: dict, result: dict) -> str:
    detail = ", ".join(f"{v}" for v in args.values() if v not in (None, "", "any"))
    label = {
        "search_knowledge": "Read about", "get_weather": "Checked the weather",
        "nearby_stays": "Looked for stays", "road_route": "Checked the road route", "find_village": "Looked for the village",
        "official_links": "Got official links", "search_guides": "Searched guides",
        "search_vehicles": "Searched vehicles", "propose_ride": "Prepared a ride request",
        "propose_booking": "Prepared a request", "list_bookings": "Looked up your trips",
        "propose_cancellation": "Prepared a cancellation", "show_my_details": "Got your details",
    }.get(name, name)
    if "error" in result:
        return f"{label}: {result['error']}"
    if name == "show_my_details":
        return label
    lists = [len(v) for v in result.values() if isinstance(v, list)]
    count = sum(lists) if lists and name != "get_weather" else None
    if result.get("elsewhere"):
        return f"{label} ({detail}): none there, {count} in other towns"
    return f"{label} ({detail})" + (f": {count} found" if count is not None else "")


_BLANK = re.compile(r"\{(first_name|name|username|account_type|age|gender|phone|email)\}")


def fill_blanks(user, reply: str) -> str:
    """Put the person's own details into the reply. Done here so the model never receives them."""
    if not user:
        return reply
    values = services.own_blanks(user)
    # Typed by the person, so shown as plain text, not as formatting.
    return _BLANK.sub(lambda found: re.sub(r"([\\`*_\[\]<>#$|~])", r"\\\1", values[found[1]]) or "not added yet", reply)


_HINGLISH = {"hai", "h", "ke", "ki", "baare", "bare", "mein", "kya", "mujhe", "batao", "bataiye", "janna", "jaanna",
             "kahan", "kaha", "aap", "ye", "ho", "gaon", "bhai", "sakte", "skte"}
_LOCATED = {  # language: (one place, closing words, map words, kinds)
    "en": ("**{name}** is a {kind} in {district} district ([{map_words}]({map})).",
           "Honestly, that's all I have on it, so I'd rather not guess. Want me to check the weather there, "
           "or find you a guide?\n\n(source: OpenStreetMap)", "see it on the map",
           {"hamlet": "small village", "town": "town"}, "village"),
    "hinglish": ("**{name}**, {district} zile mein ek {kind} hai ([{map_words}]({map})).",
                 "Sach kahoon to mujhe iske baare mein bas itna hi pata hai, andaza nahi lagaunga. Wahan ka mausam "
                 "dekh doon, ya koi guide dhoondh doon?\n\n(source: OpenStreetMap)",
                 "map par dekhein", {"hamlet": "chhota gaon", "town": "kasba"}, "gaon"),
    "hi": ("**{name}**, {district} ज़िले में एक {kind} है ([{map_words}]({map}))।",
           "सच कहूँ तो मुझे इसके बारे में बस इतना ही पता है, अंदाज़ा नहीं लगाऊँगा। वहाँ का मौसम देख दूँ, "
           "या कोई गाइड ढूँढ दूँ?\n\n(स्रोत: OpenStreetMap)",
           "नक्शे पर देखें", {"hamlet": "छोटा गाँव", "town": "कस्बा"}, "गाँव"),
}


def located_reply(message: str, villages: list[dict]) -> str:
    """The whole answer for places we can only point to, in the person's own language."""
    if re.search(r"[\u0900-\u097F]", message) or "hindi" in message.lower():
        language = "hi"
    else:
        language = "hinglish" if _HINGLISH & set(re.findall(r"[a-z]+", message.lower())) else "en"
    line, closing, map_words, kinds, other = _LOCATED[language]
    lines = [line.format(map_words=map_words, **{**v, "kind": kinds.get(v["kind"], other)}) for v in villages[:5]]
    return "\n\n".join(lines) + "\n\n" + closing


class FactCheck(BaseModel):
    adds_facts: bool


def keeps_to_the_facts(llm, reply: str, villages: list[dict]) -> bool:
    """A second look at the draft, because the writer tends to invent descriptions. Unsure means no."""
    known = "; ".join(f"{v['name']}: a {v['kind']} in {v['district']} district" for v in villages)
    prompt = ("Check a travel chatbot's reply.\n"
              f"The ONLY facts known about the place: {known}. A map link and the source OpenStreetMap are also known.\n"
              "Set adds_facts to true if the reply states or suggests anything else about the place, such as beauty, "
              "views, nature, treks, temples, history, people, seasons, altitude, distance or how to get there. "
              "Greetings, saying that nothing more is known, and offering to check weather or find a guide are fine.\n\n"
              f"REPLY:\n{reply}")
    try:
        response = llm.generate([user_message(prompt)], schema=FactCheck)
        return not FactCheck.model_validate_json(response.text).adds_facts
    except (LLMError, ValueError, TypeError):
        return False


def located_before(past: list) -> list[dict]:
    """The location-only places of the last answer, so a follow-up about them is checked too."""
    last = next((m for m in reversed(past) if m.role == "model"), None)
    if not last or not all(s.startswith(("Read about", "Looked for the village")) for s in json.loads(last.steps_json or "[]")):
        return []
    links = set(re.findall(r"https://www\.google\.com/maps/search/\?api=1&query=[\d.,-]+\d", last.content))
    if not links:
        return []
    return [v for v in knowledge.villages() if knowledge.map_link(v) in links and not knowledge.find_place(v["name"])]


def history(ctx: tools.Context) -> list[ChatMessage]:
    user_id = ctx.user.id if ctx.user else None
    return ctx.store.find(ChatMessage, sort=("id",), session_id=ctx.session_id, user_id=user_id)


def pending(ctx: tools.Context) -> PendingAction | None:
    action = ctx.store.get(PendingAction, ctx.session_id)
    return action if action and ctx.user and action.user_id == ctx.user.id else None


def resolve_pending(ctx: tools.Context, approve: bool) -> str:
    """Do (or drop) the proposed action. Only a human "yes" gets here, never the model."""
    action = pending(ctx)
    if not action:
        return "There is nothing waiting for confirmation."
    if approve and action.action != "cancel" and not ctx.user.phone:
        # The number is typed into the app's own box, so it never goes to the AI.
        return "Almost done. Type your phone number in the box below and press **Confirm**, so they can call you."
    payload = json.loads(action.payload_json)
    ctx.store.delete(action)
    if not approve:
        return "Okay, I haven't done anything. What would you like instead?"
    try:
        if action.action == "cancel":
            booking = services.cancel_booking(ctx.store, ctx.user, payload["booking_id"])
            return f"Done. **{booking.reference}** is cancelled."
        booking = services.create_booking(ctx.store, ctx.user, payload["option_id"],
                                          date.fromisoformat(payload["travel_date"]), payload["travellers"],
                                          payload.get("pickup", ""), payload.get("drop", ""))
    except services.ServiceError as error:
        return f"I couldn't complete that: {error}"
    return (f"Request sent! Reference **{booking.reference}**\n\n{booking.title}, {booking.travel_date:%d %b %Y}, "
            f"₹{booking.amount:,} a day, paid to them directly. Once they accept, their number appears "
            "under **My trips** and they can see yours.")


def save_turn(ctx: tools.Context, message: str, reply: str, steps: list[str]) -> None:
    user_id = ctx.user.id if ctx.user else None
    ctx.store.save(ChatMessage(session_id=ctx.session_id, user_id=user_id, role="user", content=message))
    ctx.store.save(ChatMessage(session_id=ctx.session_id, user_id=user_id, role="model", content=reply,
                                steps_json=json.dumps(steps)))


def chat(ctx: tools.Context, message: str, llm, prompt_name: str = "system_agent_v13") -> dict:
    """One user turn: guardrails, then the tool loop, then output checks."""
    started = time.perf_counter()
    steps, evidence, calls, tokens, blocked = [], [], [], 0, None
    options = {}  # guides and vehicles found in this turn, shown as cards with a Book button

    if pending(ctx) and (YES.match(message) or NO.match(message)):
        reply = resolve_pending(ctx, bool(YES.match(message)))
    elif blocked := guardrails.check_input(message):
        reply = guardrails.REFUSALS[blocked]
    else:
        past = history(ctx)[-HISTORY_LIMIT:]
        contents = [(user_message if m.role == "user" else model_message)(m.content) for m in past]
        contents.append(user_message(message))
        said = " ".join([m.content for m in past] + [message])
        reply = ""
        for _ in range(MAX_ROUNDS):
            response = llm.generate(contents, system=system_prompt(ctx, prompt_name), tools=tools.DECLARATIONS)
            tokens += total_tokens(response)
            requested = response.function_calls or []
            if not requested:
                reply = (response.text or "").strip()
                break
            # Send the model's own turn back unchanged (it carries thought signatures).
            contents.append(response.candidates[0].content)
            parts = []
            for call in requested:
                args = dict(call.args or {})
                guessed = guardrails.guessed_values(args, said) if call.name in ("search_guides", "search_vehicles") else []
                if guessed:
                    result = {"error": f"The user has not told you the {', '.join(guessed)}. Do not guess: ask them."}
                else:
                    result = tools.run_tool(ctx, call.name, args)
                calls.append({"tool": call.name, "args": args, "ok": "error" not in result})
                evidence.append(result)
                for kind, found in (("G", result.get("guides")), ("V", result.get("vehicles"))):
                    options.update({f"{kind}:{x['id']}": x | {"option_id": f"{kind}:{x['id']}"} for x in found or []})
                if not guessed:
                    steps.append(describe(call.name, args, result))
                parts.append(types.Part.from_function_response(name=call.name, response=result))
            contents.append(types.Content(role="user", parts=parts))
        if not reply:
            reply = "I couldn't finish that. Could you ask that in a simpler way?"
        reply = guardrails.check_output(reply, evidence, said)
        searched = any(c["tool"] in ("search_guides", "search_vehicles") for c in calls)
        if searched and not options:  # the app shows no card, whatever the model says
            reply = guardrails.drop_book_button_talk(reply) or "No one is available to book right now."
        # Nothing but a location to tell: the model writes the answer, and it is checked before it is shown.
        located = []
        if not calls:
            located = located_before(past)
        elif all(c["tool"] in ("search_knowledge", "find_village") for c in calls) \
                and all(r.get("only_location") for r in evidence):
            located = list({(v["lat"], v["lon"]): v for r in evidence for v in r["villages"]}.values())
        if located and not keeps_to_the_facts(llm, reply, located):
            reply = located_reply(message, [v | {"map": knowledge.map_link(v)} for v in located])
        # Said by the app itself, so it does not depend on the model remembering.
        asked = " ".join([message] + [str(v) for c in calls for v in c["args"].values()])
        if notice := knowledge.closed_notice(asked, date.today()):
            reply = f"{notice}\n\n{reply}"

    save_turn(ctx, message, reply, steps)
    observability.log_run(kind="chat", model=getattr(llm, "model", "fake"), prompt=prompt_name, message=message,
                          reply=reply, tools=calls, tokens=tokens, blocked=blocked,
                          seconds=round(time.perf_counter() - started, 2))
    action = pending(ctx)
    # If the model looked the details up but left no blank, the person still gets an answer.
    if any(c["tool"] == "show_my_details" and c["ok"] for c in calls) and not _BLANK.search(reply):
        reply += ("\n\nHere is what you told us: your name is {name}, age {age}, gender {gender}, "
                  "phone {phone}, email {email}.")
    # Filled in after the turn is saved, so the values are never in the history the model reads later.
    return {"reply": fill_blanks(ctx.user, reply), "steps": steps, "tool_calls": calls, "blocked": blocked, "options": list(options.values()),
            "pending": action.summary if action else None,
            "pending_action": action.action if action else None}
