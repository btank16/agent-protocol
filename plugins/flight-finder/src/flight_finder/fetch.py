"""Fetch Google Flights results, with retries and an optional SerpApi fallback."""

from __future__ import annotations

import logging
import os
import random
import time
from datetime import date

from curl_cffi import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from .models import FlightOffer, Layover
from .parse import parse_results
from .tfs import LegSpec, build_url

log = logging.getLogger(__name__)

SERPAPI_ENDPOINT = "https://serpapi.com/search"

# Google degrades under rapid requests by returning HTTP 200 with the results
# stripped out rather than an error status. Observed directly: two back-to-back
# requests, the second came back 200 with the search form correctly populated
# and zero result rows. Retrying only on 5xx/429 would silently report "no
# flights found", so an empty parse is treated as retryable.
MIN_DELAY_S = 2.5
MAX_DELAY_S = 5.0


class EmptyResultsError(RuntimeError):
    """A 200 response that contained no flight rows — usually soft rate limiting."""


class BlockedError(RuntimeError):
    """Google served a consent wall or challenge page."""


def _polite_delay() -> None:
    time.sleep(random.uniform(MIN_DELAY_S, MAX_DELAY_S))


def _fetch_html(url: str) -> str:
    response = requests.get(url, impersonate="chrome", timeout=60)
    if response.status_code in (429, 503):
        raise EmptyResultsError(f"rate limited with HTTP {response.status_code}")
    response.raise_for_status()
    text = response.text
    if "/sorry/index" in text or "unusual traffic" in text:
        raise BlockedError("Google served a challenge page; back off and try again later")
    return text


def search_leg(
    leg: LegSpec,
    *,
    direction: str,
    adults: int = 1,
    seat: str = "economy",
    currency: str = "USD",
    keep_raw: bool = True,
) -> list[FlightOffer]:
    """One request covering the full origin x destination matrix for one date."""
    url = build_url(leg, adults=adults, seat=seat, currency=currency)

    # One retry loop covering fetch and parse together, because the failure we
    # actually see is a successful response whose results are missing.
    @retry(
        retry=retry_if_exception_type((EmptyResultsError, requests.RequestsError)),
        wait=wait_exponential_jitter(initial=4, max=40),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def attempt() -> list[FlightOffer]:
        html = _fetch_html(url)
        offers = parse_results(
            html,
            search_date=date.fromisoformat(leg.date),
            direction=direction,
            keep_raw=keep_raw,
        )
        if not offers:
            raise EmptyResultsError(
                f"no rows parsed for {leg.origins}->{leg.destinations} on {leg.date}"
            )
        return offers

    try:
        return attempt()
    except (EmptyResultsError, BlockedError, requests.RequestsError) as exc:
        log.warning("google fetch failed for %s: %s", leg, exc)
        fallback = _serpapi_search(leg, direction=direction, adults=adults, currency=currency)
        if fallback:
            log.info("recovered %d offers from SerpApi fallback", len(fallback))
            return fallback
        raise


def _serpapi_search(
    leg: LegSpec,
    *,
    direction: str,
    adults: int,
    currency: str,
) -> list[FlightOffer]:
    """Fallback path. Only active when SERPAPI_API_KEY is set.

    SerpApi searches one airport pair at a time, so a multi-airport leg costs
    one search credit per pair here versus a single free request to Google.
    """
    api_key = os.environ.get("SERPAPI_API_KEY")
    if not api_key:
        return []

    offers: list[FlightOffer] = []
    for origin in leg.origins:
        for destination in leg.destinations:
            params = {
                "engine": "google_flights",
                "type": 2,  # one-way
                "departure_id": origin,
                "arrival_id": destination,
                "outbound_date": leg.date,
                "adults": adults,
                "currency": currency,
                "hl": "en",
                "api_key": api_key,
            }
            try:
                payload = requests.get(SERPAPI_ENDPOINT, params=params, timeout=60).json()
            except Exception as exc:  # noqa: BLE001 - fallback must never mask the original failure
                log.warning("serpapi request failed for %s-%s: %s", origin, destination, exc)
                continue
            offers.extend(_offers_from_serpapi(payload, leg=leg, direction=direction, currency=currency))
            _polite_delay()
    return offers


def _offers_from_serpapi(payload: dict, *, leg: LegSpec, direction: str, currency: str) -> list[FlightOffer]:
    """Normalize SerpApi's JSON into the same model the HTML parser produces."""
    from datetime import datetime

    offers: list[FlightOffer] = []
    groups = (payload.get("best_flights") or []) + (payload.get("other_flights") or [])
    for group in groups:
        segments = group.get("flights") or []
        if not segments:
            continue
        first, last = segments[0], segments[-1]
        try:
            depart = datetime.fromisoformat(first["departure_airport"]["time"])
            arrive = datetime.fromisoformat(last["arrival_airport"]["time"])
        except (KeyError, ValueError):
            continue

        offers.append(
            FlightOffer(
                direction=direction,
                search_date=date.fromisoformat(leg.date),
                origin_name=first["departure_airport"].get("name", ""),
                origin_iata=first["departure_airport"].get("id"),
                dest_name=last["arrival_airport"].get("name", ""),
                dest_iata=last["arrival_airport"].get("id"),
                depart_local=depart,
                arrive_local=arrive,
                duration_min=group.get("total_duration") or sum(s.get("duration", 0) for s in segments),
                stops=max(len(segments) - 1, 0),
                airline=", ".join(dict.fromkeys(s.get("airline", "") for s in segments if s.get("airline"))),
                price=group.get("price"),
                currency=currency,
                layovers=[
                    Layover(
                        seq=index + 1,
                        airport_name=item.get("name", ""),
                        airport_iata=item.get("id"),
                        minutes=item.get("duration", 0),
                    )
                    for index, item in enumerate(group.get("layovers") or [])
                ],
                source="serpapi",
            )
        )
    return offers


def search_all(
    legs: list[tuple[LegSpec, str]],
    *,
    adults: int = 1,
    seat: str = "economy",
    currency: str = "USD",
    keep_raw: bool = True,
    progress=None,
) -> list[FlightOffer]:
    """Run every (leg, direction) sequentially with a polite delay between them."""
    collected: list[FlightOffer] = []
    for index, (leg, direction) in enumerate(legs):
        if index:
            _polite_delay()
        offers = search_leg(
            leg,
            direction=direction,
            adults=adults,
            seat=seat,
            currency=currency,
            keep_raw=keep_raw,
        )
        collected.extend(offers)
        if progress:
            progress(leg, direction, len(offers))
    return collected
