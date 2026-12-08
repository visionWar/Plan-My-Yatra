"""Phase 1: the one place that talks to Gemini."""

import os
import time

from google import genai
from google.genai import errors, types

from . import config


class LLMError(Exception):
    """A message that is safe and useful to show the user."""


class Gemini:
    def __init__(self, model: str | None = None):
        self.model = model or config.MODEL
        self._client = None

    @property
    def client(self):
        if self._client is None:
            if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
                raise LLMError("No Gemini API key. Add GEMINI_API_KEY to the .env file and restart.")
            self._client = genai.Client()
        return self._client

    def generate(self, contents, system: str | None = None, tools: list[dict] | None = None,
                 schema=None, thinking: str = "low", retries: int = 2):
        """One model call. `tools` are {name, description, parameters} dicts."""
        settings = dict(system_instruction=system, thinking_config=types.ThinkingConfig(thinking_level=thinking))
        if tools:
            settings["tools"] = [types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t["name"], description=t["description"],
                                          parameters_json_schema=t["parameters"]) for t in tools])]
        if schema:
            settings |= dict(response_mime_type="application/json", response_schema=schema)
        for attempt in range(retries + 1):
            try:
                return self.client.models.generate_content(
                    model=self.model, contents=contents, config=types.GenerateContentConfig(**settings))
            except errors.APIError as error:
                if error.code == 429 and "PerDay" in str(error):
                    raise LLMError("Today's free AI limit is used up. Please try again tomorrow.") from None
                if error.code in (429, 500, 503) and attempt < retries:
                    time.sleep(3 * (attempt + 1))
                    continue
                if error.code == 429:
                    raise LLMError("The free Gemini limit is reached. Wait a minute and try again.") from None
                if error.code in (400, 401, 403) and "API key" in (error.message or ""):
                    raise LLMError("Gemini rejected the API key. Check the .env file.") from None
                raise LLMError(f"Gemini error {error.code}. Please try again.") from None
            except LLMError:
                raise
            except Exception as error:  # network problems and the like
                raise LLMError(f"Could not reach Gemini ({type(error).__name__}).") from None


def user_message(text: str) -> dict:
    return {"role": "user", "parts": [{"text": text}]}


def model_message(text: str) -> dict:
    return {"role": "model", "parts": [{"text": text}]}


def total_tokens(response) -> int:
    usage = getattr(response, "usage_metadata", None)
    return (getattr(usage, "total_token_count", 0) or 0) if usage else 0
