"""Phase 3: Pydantic schemas. Nothing from the LLM or the browser is trusted until it fits one."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import MAX_TRAVELLERS

Preference = Literal["any", "train", "bus", "flight", "cab"]


class TripDraft(BaseModel):
    """What the LLM pulls out of free text. Every field may be missing."""

    origin: str | None = None
    destination: str | None = None
    travel_date: str | None = Field(None, description="YYYY-MM-DD")
    travellers: int | None = None
    budget_inr: int | None = None
    transport_preference: Preference | None = None


class TripRequest(BaseModel):
    """A trip that is complete and sensible enough to search."""

    origin: str = Field(min_length=2)
    destination: str = Field(min_length=2)
    travel_date: date
    travellers: int = Field(1, ge=1, le=MAX_TRAVELLERS)
    budget_inr: int | None = Field(None, gt=0)
    transport_preference: Preference = "any"

    @field_validator("travel_date")
    @classmethod
    def not_in_the_past(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("travel date is in the past")
        return value

    @model_validator(mode="after")
    def two_different_places(self):
        if self.origin.strip().lower() == self.destination.strip().lower():
            raise ValueError("origin and destination are the same place")
        return self


