"""Phase 2 and 3 features: itinerary, packing list and turning free text into a TripRequest."""

import json
from datetime import date

from pydantic import ValidationError

from . import knowledge, observability
from .config import load_prompt
from .llm import total_tokens, user_message
from .models import TripDraft, TripRequest


def _generate(llm, kind: str, prompt: str, thinking: str = "low") -> str:
    response = llm.generate([user_message(prompt)], system=load_prompt("system_planner"), thinking=thinking)
    observability.log_run(kind=kind, model=getattr(llm, "model", "fake"), tokens=total_tokens(response))
    return (response.text or "").strip()


def reference(destination: str) -> str:
    """Retrieved facts to put in the prompt, so the plan rests on something real."""
    found = knowledge.search_places(destination, limit=3)
    cards = [knowledge.card(p, 1500) for p in found]
    return "\n\n".join(f"{c['name']}: {c['about']} {c.get('season', '')}" for c in cards) or "Nothing found."


def itinerary(llm, destination: str, origin: str, days: int, travellers: int, budget: int, interests: str) -> str:
    prompt = load_prompt("itinerary_template").format(
        destination=destination, origin=origin, days=days, travellers=travellers,
        budget=budget, interests=interests or "sightseeing and local food",
        today=f"{date.today():%d %B %Y}", reference=reference(destination))
    return _generate(llm, "itinerary", prompt, thinking="medium")


def packing_list(llm, destination: str, month: str, days: int, activities: str) -> str:
    prompt = load_prompt("packing_template").format(
        destination=destination, month=month, days=days, activities=activities or "sightseeing",
        reference=reference(destination))
    return _generate(llm, "packing", prompt)


QUESTIONS = {
    "origin": "Which city are you starting from?",
    "destination": "Where would you like to go?",
    "travel_date": "Which date do you want to travel?",
}


def _check(draft: TripDraft) -> tuple[TripRequest | None, str | None]:
    """(trip, None) when complete, (None, question) when something is missing or wrong."""
    values = {k: v for k, v in draft.model_dump().items() if v is not None}
    for field, question in QUESTIONS.items():
        if not values.get(field):
            return None, question
    for field in ("origin", "destination"):
        values[field] = knowledge.find_area(values[field]) or values[field]
    try:
        return TripRequest.model_validate(values), None
    except ValidationError as error:
        problem = error.errors()[0]
        name = ".".join(map(str, problem["loc"])) or "trip"
        return None, f"Please check the {name.replace('_', ' ')}: {problem['msg'].removeprefix('Value error, ')}."


def extract_trip(llm, text: str) -> dict:
    """Free text to a validated trip. If validation fails, the model gets one retry with the error."""
    prompt = (f"Today is {date.today():%A %Y-%m-%d}. Extract the trip from the message. "
              "Use null for anything not said. Never guess a city or date. "
              f"The message may be English, Hindi or Hinglish ('kal' means tomorrow when talking about plans).\n\nMessage: {text}")
    draft, trip, question = TripDraft(), None, None
    for _ in range(2):
        response = llm.generate([user_message(prompt)], schema=TripDraft)
        try:
            draft = TripDraft.model_validate(json.loads(response.text))
        except (ValidationError, ValueError, TypeError) as error:
            prompt += f"\n\nYour last answer was invalid: {error}. Return valid JSON."
            question = "Could you tell me where from, where to and when?"
            continue
        trip, question = _check(draft)
        if trip or question in QUESTIONS.values():
            break
        prompt += f"\n\nCheck your answer {draft.model_dump_json()}. Problem: {question}"
    observability.log_run(kind="extract", model=getattr(llm, "model", "fake"), message=text, ok=bool(trip))
    return {"trip": trip.model_dump(mode="json") if trip else None, "question": question,
            "draft": draft.model_dump()}
