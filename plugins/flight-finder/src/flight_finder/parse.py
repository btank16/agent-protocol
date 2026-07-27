"""Extract flight offers from a Google Flights results page.

Every field lives in the `aria-label` attributes of each `li.pIav2d` row, which
is the most stable surface on the page: the class names and DOM shape churn, but
the accessibility text is user-facing copy and changes far less often.
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta

from selectolax.lexbor import LexborHTMLParser

from .models import FlightOffer, Layover

FLIGHT_ROW_SELECTOR = "li.pIav2d"

# "From 175 US dollars. Nonstop flight with Alaska. Leaves San Francisco
#  International Airport at 1:41 PM on Tuesday, September 15 and arrives at John
#  F. Kennedy International Airport at 10:29 PM on Tuesday, September 15.
#  Total duration 5 hr 48 min."
_HEADER_RE = re.compile(
    r"From (?P<price>[\d,]+) (?P<currency>[A-Za-z ]+?)\.\s*"
    r"(?P<stops>Nonstop|\d+ stops?) flight with (?P<airline>.+?)\.\s*"
    r"Leaves (?P<origin>.+?) at (?P<dep_time>\d{1,2}:\d{2} [AP]M) on "
    r"(?P<dep_date>[A-Za-z]+, [A-Za-z]+ \d{1,2})"
    r" and arrives at (?P<dest>.+?) at (?P<arr_time>\d{1,2}:\d{2} [AP]M) on "
    r"(?P<arr_date>[A-Za-z]+, [A-Za-z]+ \d{1,2})\.\s*"
    r"Total duration (?P<duration>[\dhrmin ]+?)\.",
    re.DOTALL,
)

# "Layover (1 of 1) is a 3 hr 37 min layover at Hartsfield-Jackson Atlanta
#  International Airport in Atlanta." — optionally prefixed "Overnight ".
_LAYOVER_RE = re.compile(
    r"(?:Overnight l|L)ayover \((?P<seq>\d+) of \d+\) is an? (?P<duration>[\dhrmin ]+?) "
    r"(?:overnight )?layover at (?P<airport>.+?)(?: in (?P<city>.+?))?\.",
    re.DOTALL,
)

_DURATION_RE = re.compile(r"(?:(\d+) hr)?\s*(?:(\d+) min)?")

_CURRENCY_WORDS = {
    "US dollars": "USD",
    "Canadian dollars": "CAD",
    "Australian dollars": "AUD",
    "euros": "EUR",
    "British pounds": "GBP",
    "Japanese yen": "JPY",
}

# Google quotes round-trip totals when the trip flag is not one-way. If this
# string ever appears we are storing wrong prices, so fail loudly.
ROUND_TRIP_MARKER = "round trip total"


class RoundTripPriceError(RuntimeError):
    """The page quoted round-trip totals, meaning the tfs trip flag was wrong."""


def _normalize(text: str) -> str:
    """Unescape entities and flatten whitespace.

    Google separates the time from AM/PM with a narrow no-break space (U+202F),
    and attribute values can carry newlines and indentation, so every run of
    whitespace collapses to a single space before matching.
    """
    unescaped = html.unescape(text).replace("\u202f", " ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", unescaped).strip()


def _parse_duration(text: str) -> int:
    match = _DURATION_RE.match(text.strip())
    if not match:
        raise ValueError(f"unparseable duration {text!r}")
    hours, minutes = match.group(1), match.group(2)
    total = int(hours or 0) * 60 + int(minutes or 0)
    if total <= 0:
        raise ValueError(f"non-positive duration {text!r}")
    return total


def _resolve_date(label_date: str, search_date: date, *, not_before: date) -> date:
    """Attach a year to a label like 'Tuesday, September 15'.

    Labels carry no year, so a December -> January flight would otherwise land in
    the wrong year. Pick the year that puts the date on or after `not_before`
    and within a few days of it.
    """
    _, monthday = label_date.split(", ", 1)
    for year in (search_date.year, search_date.year + 1):
        try:
            candidate = datetime.strptime(f"{monthday} {year}", "%B %d %Y").date()
        except ValueError:
            continue  # Feb 29 in a non-leap year
        if not_before <= candidate <= not_before + timedelta(days=4):
            return candidate
    raise ValueError(f"cannot place {label_date!r} near {not_before}")


def _aria_labels(fragment) -> list[str]:
    labels = []
    for node in fragment.css("[aria-label]"):
        value = node.attributes.get("aria-label")
        if value:
            labels.append(_normalize(value))
    return labels


def parse_results(
    page_html: str,
    *,
    search_date: date,
    direction: str,
    keep_raw: bool = True,
) -> list[FlightOffer]:
    """Parse every flight row on the page. Airport IATA codes are resolved later."""
    tree = LexborHTMLParser(page_html)
    offers: list[FlightOffer] = []

    for row in tree.css(FLIGHT_ROW_SELECTOR):
        labels = _aria_labels(row)
        header = next((l for l in labels if _HEADER_RE.search(l)), None)
        if header is None:
            continue

        if ROUND_TRIP_MARKER in header:
            raise RoundTripPriceError(
                "Google returned round-trip totals, so every price would be wrong. "
                "The tfs trip flag must be 2 (one-way). Offending label: "
                f"{header[:120]!r}"
            )

        match = _HEADER_RE.search(header)
        assert match is not None  # guarded by the `next` above

        stops_text = match.group("stops")
        stops = 0 if stops_text == "Nonstop" else int(stops_text.split()[0])

        depart_date = _resolve_date(match.group("dep_date"), search_date, not_before=search_date)
        arrive_date = _resolve_date(match.group("arr_date"), search_date, not_before=depart_date)

        depart_local = datetime.combine(
            depart_date, datetime.strptime(match.group("dep_time"), "%I:%M %p").time()
        )
        arrive_local = datetime.combine(
            arrive_date, datetime.strptime(match.group("arr_time"), "%I:%M %p").time()
        )

        layovers = []
        for label in labels:
            lay = _LAYOVER_RE.search(label)
            if lay:
                layovers.append(
                    Layover(
                        seq=int(lay.group("seq")),
                        airport_name=lay.group("airport").strip(),
                        city=(lay.group("city") or "").strip() or None,
                        minutes=_parse_duration(lay.group("duration")),
                    )
                )
        layovers = sorted({(l.seq, l.airport_name): l for l in layovers}.values(), key=lambda l: l.seq)

        currency_word = match.group("currency").strip()
        offers.append(
            FlightOffer(
                direction=direction,
                search_date=search_date,
                origin_name=match.group("origin").strip(),
                dest_name=match.group("dest").strip(),
                depart_local=depart_local,
                arrive_local=arrive_local,
                duration_min=_parse_duration(match.group("duration")),
                stops=stops,
                airline=match.group("airline").strip(),
                price=float(match.group("price").replace(",", "")),
                currency=_CURRENCY_WORDS.get(currency_word, currency_word),
                layovers=layovers,
                raw_label=header if keep_raw else None,
            )
        )

    return offers


def dedupe(offers: list[FlightOffer]) -> list[FlightOffer]:
    """Collapse fare-brand duplicates of the same physical flight, keeping min price."""
    best: dict[tuple, FlightOffer] = {}
    for offer in offers:
        current = best.get(offer.dedupe_key)
        if current is None:
            best[offer.dedupe_key] = offer
            continue
        if offer.price is not None and (current.price is None or offer.price < current.price):
            best[offer.dedupe_key] = offer
    return list(best.values())
