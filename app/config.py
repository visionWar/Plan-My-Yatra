"""Settings shared by the whole app."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

PROMPTS_DIR = ROOT / "prompts"
KNOWLEDGE_DIR = ROOT / "knowledge"
LOG_FILE = ROOT / "logs" / "runs.jsonl"

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(ROOT / 'data' / 'uttarakhand.db').as_posix()}")

# When this is set (a "mongodb+srv://..." address), records are kept in MongoDB instead.
MONGODB_URI = os.getenv("MONGODB_URI", "").strip()
MONGODB_DB = os.getenv("MONGODB_DB", "plan_my_yatra")

MAX_TRAVELLERS = 9
LLM_CALLS_PER_MINUTE = 15
GUEST_CALLS_PER_MINUTE = 60  # all visitors who are not signed in, together
SIGNUPS_PER_HOUR = 10  # new accounts from one visitor
SIGNUPS_PER_HOUR_ALL = 60  # new accounts from everyone together
LOGIN_ATTEMPTS = 5  # wrong passwords allowed for one username...
LOGIN_WINDOW_MINUTES = 15  # ...within this time
SESSION_HOURS = 24  # a sign-in stops working after this


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8")
