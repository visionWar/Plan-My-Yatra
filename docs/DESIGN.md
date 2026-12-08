# Design note

## How a message travels

1. The Streamlit page sends it to `POST /chat` with a session id (and a token if signed in).
2. The API rate limit allows 15 AI calls per person per minute.
3. Input guardrails refuse injection, abuse and obvious off-topic requests without calling the model.
4. The agent sends history, the system prompt and tool schemas to Gemini.
5. A guide search that uses a town or date nobody mentioned is refused, so the model has to ask.
   Otherwise, when Gemini asks for a tool, arguments are validated with Pydantic; the code runs it and returns data.
6. After the final text, output guardrails check rupee amounts against the tool results.
7. The turn is saved to the database and logged with personal details masked.

## Choices and why

| Choice | Why | Cost of the choice |
|---|---|---|
| Hand-written agent loop | Every step is visible while learning | More code than a framework |
| The model can only *propose* bookings | A prompt trick cannot spend money | One extra tap for the user |
| Booking ids are re-priced on the server | The browser and the model cannot set a price | Ids must encode route and date |
| Saved Wikipedia and OpenStreetMap data | Real, free, works offline, every answer has a source | Gets stale; thin for small places |
| Word-matching search, no embeddings | Easy to read and test | Misses synonyms and Hindi script |
| Book only our own partners | No partner contracts or payment handling | Everything else is a link |
| SQLite | Nothing to install | One writer at a time |
| One `services.py` for rules | API and agent cannot disagree | |

## What breaks first with 1,000 users

1. **Gemini quota.** The free tier runs out almost at once. Add billing, a queue and per-user budgets.
2. **SQLite writes.** Move to PostgreSQL through `DATABASE_URL` (needs a driver; not tested here).
3. **In-memory rate limit and cache.** Each server process has its own. Use Redis.
4. **Long chats.** Only the last 20 messages are sent; summarise older ones if needed.

## Known limits

- Guardrails are pattern based. A determined attacker can rephrase around them; the
  confirm-before-sending rule is the real protection.
- The amount check covers rupee figures only. Nothing checks place facts against the source text.
- A sign-in lasts 24 hours and ends on sign out. Five wrong passwords lock that username for
  15 minutes, so someone who knows a username can lock its owner out for a while. The count is
  kept in memory, and one password tried across many usernames is not limited.
- Admin ID checks happen outside the app.
