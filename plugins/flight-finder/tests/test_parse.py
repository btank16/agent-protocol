"""Parser tests against captured Google Flights pages — no network."""

import gzip
from datetime import date
from pathlib import Path

import pytest

from flight_finder.parse import ROUND_TRIP_MARKER, RoundTripPriceError, dedupe, parse_results

FIXTURES = Path(__file__).parent / "fixtures"
SEARCH_DATE = date(2026, 9, 15)


def load_fixture(name: str) -> str:
    """Fixtures are stored gzipped — the raw pages are 3-4 MB each, and git
    would keep every byte of them forever."""
    with gzip.open(FIXTURES / f"{name}.html.gz", "rt", encoding="utf-8") as handle:
        return handle.read()


@pytest.fixture(scope="module")
def single_pair():
    return parse_results(load_fixture("oneway_sfo_jfk"), search_date=SEARCH_DATE, direction="outbound")


@pytest.fixture(scope="module")
def multi_airport():
    return parse_results(load_fixture("oneway_bayarea_nyc"), search_date=SEARCH_DATE, direction="outbound")


def test_extracts_every_row(single_pair):
    assert len(single_pair) == 50


def test_multi_airport_covers_the_matrix(multi_airport):
    """One request spans several airport pairs, which is what keeps request counts flat."""
    assert len(multi_airport) == 84
    pairs = {(o.origin_name, o.dest_name) for o in multi_airport}
    assert len(pairs) == 6


def test_every_offer_has_the_required_fields(single_pair):
    for offer in single_pair:
        assert offer.duration_min > 0
        assert offer.stops >= 0
        assert offer.airline
        assert offer.price and offer.price > 0
        assert offer.arrive_local > offer.depart_local


def test_departs_on_the_searched_date(single_pair):
    assert all(o.depart_local.date() == SEARCH_DATE for o in single_pair)


def test_overnight_flights_roll_to_the_next_day(single_pair):
    """A 22:35 departure arriving 06:59 must land on the following date."""
    overnight = [o for o in single_pair if o.arrives_next_day]
    assert overnight, "fixture should contain at least one overnight flight"
    for offer in overnight:
        assert offer.arrive_local.date() > offer.depart_local.date()


def test_layovers_attach_to_the_right_flight(single_pair):
    connecting = [o for o in single_pair if o.stops > 0]
    assert connecting
    for offer in connecting:
        assert len(offer.layovers) == offer.stops
        for layover in offer.layovers:
            assert layover.minutes > 0
            assert layover.airport_name


def test_nonstop_flights_have_no_layovers(single_pair):
    assert all(not o.layovers for o in single_pair if o.stops == 0)


def test_known_atl_layover_is_parsed(single_pair):
    """The 3 hr 37 min Atlanta connection observed when the parser was written."""
    matches = [
        layover
        for offer in single_pair
        for layover in offer.layovers
        if "Atlanta" in layover.airport_name
    ]
    assert matches
    assert any(layover.minutes == 217 for layover in matches)


def test_prices_are_one_way(single_pair):
    """Round-trip totals would mean the tfs trip flag regressed."""
    assert all(ROUND_TRIP_MARKER not in (o.raw_label or "") for o in single_pair)


def test_round_trip_page_raises():
    page = """
    <li class="pIav2d"><div aria-label="From 349 US dollars round trip total.
    Nonstop flight with Alaska. Leaves San Francisco International Airport at
    1:41 PM on Tuesday, September 15 and arrives at John F. Kennedy International
    Airport at 10:29 PM on Tuesday, September 15. Total duration 5 hr 48 min."></div></li>
    """
    with pytest.raises(RoundTripPriceError):
        parse_results(page, search_date=SEARCH_DATE, direction="outbound")


def test_dedupe_collapses_fare_brands(single_pair):
    deduped = dedupe(single_pair)
    assert len(deduped) < len(single_pair)
    assert len({o.dedupe_key for o in deduped}) == len(deduped)


def test_dedupe_keeps_the_cheapest(single_pair):
    by_key = {}
    for offer in single_pair:
        by_key.setdefault(offer.dedupe_key, []).append(offer.price)
    for offer in dedupe(single_pair):
        assert offer.price == min(by_key[offer.dedupe_key])


def test_empty_page_yields_nothing():
    """Google soft-rate-limits with a 200 that has no rows; that must parse to []."""
    assert parse_results("<html><body></body></html>", search_date=SEARCH_DATE, direction="outbound") == []
