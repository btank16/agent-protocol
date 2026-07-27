"""Build the Google Flights `tfs` search parameter.

Regenerate the protobuf bindings after editing flights.proto:

    uv run python -m grpc_tools.protoc -I src/flight_finder/proto \\
        --python_out=src/flight_finder/proto src/flight_finder/proto/flights.proto
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from urllib.parse import urlencode

from .proto import flights_pb2

BASE_URL = "https://www.google.com/travel/flights"

SEAT_CLASSES = {"economy": 1, "premium": 2, "business": 3, "first": 4}

TRIP_ONE_WAY = 2

# Constants observed in real requests. See flights.proto.
_UNKNOWN_1 = 28
_UNKNOWN_2 = 2
_UNKNOWN_14 = 1


@dataclass(frozen=True)
class LegSpec:
    """One dated search across a full origin x destination matrix."""

    date: str  # YYYY-MM-DD
    origins: tuple[str, ...]
    destinations: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.origins:
            raise ValueError(f"leg on {self.date} has no origin airports")
        if not self.destinations:
            raise ValueError(f"leg on {self.date} has no destination airports")


def build_tfs(
    leg: LegSpec,
    *,
    adults: int = 1,
    seat: str = "economy",
) -> str:
    """Serialize a one-way search to the base64url `tfs` parameter."""
    if seat not in SEAT_CLASSES:
        raise ValueError(f"unknown seat class {seat!r}; expected one of {sorted(SEAT_CLASSES)}")
    if adults < 1:
        raise ValueError("adults must be >= 1")

    query = flights_pb2.Query()
    query.unknown_1 = _UNKNOWN_1
    query.unknown_2 = _UNKNOWN_2
    query.adults = adults
    query.seat = SEAT_CLASSES[seat]
    query.unknown_14 = _UNKNOWN_14
    # Always one-way. Round-trip would make Google quote round-trip totals for a
    # single-leg query, silently corrupting every price we store.
    query.trip = TRIP_ONE_WAY

    pb_leg = query.legs.add()
    pb_leg.date = leg.date
    for code in leg.origins:
        airport = pb_leg.origin.add()
        airport.kind = 1
        airport.code = code
    for code in leg.destinations:
        airport = pb_leg.dest.add()
        airport.kind = 1
        airport.code = code

    raw = query.SerializeToString()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def build_url(
    leg: LegSpec,
    *,
    adults: int = 1,
    seat: str = "economy",
    currency: str = "USD",
    language: str = "en",
) -> str:
    """Full Google Flights URL for a one-way search."""
    params = {
        "hl": language,
        "curr": currency,
        "tfs": build_tfs(leg, adults=adults, seat=seat),
    }
    return f"{BASE_URL}?{urlencode(params)}"


def decode_tfs(tfs: str) -> flights_pb2.Query:
    """Parse a `tfs` string back into a Query. Used by tests and for debugging."""
    padding = "=" * (-len(tfs) % 4)
    query = flights_pb2.Query()
    query.ParseFromString(base64.urlsafe_b64decode(tfs + padding))
    return query
