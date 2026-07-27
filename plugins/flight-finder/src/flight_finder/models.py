"""Validated shapes passed between parsing, storage, and ranking."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator


class Layover(BaseModel):
    seq: int
    airport_name: str
    airport_iata: str | None = None
    city: str | None = None
    minutes: int = Field(ge=0)


class FlightOffer(BaseModel):
    """One flight as listed by Google Flights, always one-way."""

    direction: str  # "outbound" | "return"
    search_date: date

    origin_name: str
    origin_iata: str | None = None
    dest_name: str
    dest_iata: str | None = None

    depart_local: datetime
    arrive_local: datetime
    depart_utc: datetime | None = None
    arrive_utc: datetime | None = None

    duration_min: int = Field(gt=0)
    stops: int = Field(ge=0)
    airline: str

    price: float | None = None
    currency: str = "USD"

    layovers: list[Layover] = Field(default_factory=list)
    source: str = "google"
    raw_label: str | None = None

    @field_validator("direction")
    @classmethod
    def _check_direction(cls, v: str) -> str:
        if v not in {"outbound", "return"}:
            raise ValueError(f"direction must be 'outbound' or 'return', got {v!r}")
        return v

    @property
    def arrives_next_day(self) -> bool:
        return self.arrive_local.date() > self.depart_local.date()

    @property
    def dedupe_key(self) -> tuple:
        """Google lists the same physical flight under several fare brands."""
        return (
            self.search_date,
            self.origin_name,
            self.dest_name,
            self.depart_local,
            self.arrive_local,
            self.airline,
            self.stops,
        )
