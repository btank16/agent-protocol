import pytest

from flight_finder.tfs import LegSpec, build_tfs, build_url, decode_tfs

# Captured from a request that was confirmed to return one-way prices.
KNOWN_GOOD = "CBwQAhoeEgoyMDI2LTA5LTE1agcIARIDU0ZPcgcIARIDSkZLQAFIAXABmAEC"


def test_reproduces_known_good_string():
    assert build_tfs(LegSpec("2026-09-15", ("SFO",), ("JFK",))) == KNOWN_GOOD


def test_trip_flag_is_one_way():
    """trip=1 makes Google quote round-trip totals, corrupting every price."""
    assert decode_tfs(build_tfs(LegSpec("2026-09-15", ("SFO",), ("JFK",)))).trip == 2


def test_multi_airport_round_trips():
    leg = LegSpec("2026-09-15", ("SFO", "OAK", "SJC"), ("JFK", "EWR", "LGA"))
    decoded = decode_tfs(build_tfs(leg))
    assert [a.code for a in decoded.legs[0].origin] == ["SFO", "OAK", "SJC"]
    assert [a.code for a in decoded.legs[0].dest] == ["JFK", "EWR", "LGA"]


def test_seat_and_passengers():
    decoded = decode_tfs(
        build_tfs(LegSpec("2026-09-15", ("SFO",), ("JFK",)), adults=3, seat="business")
    )
    assert (decoded.adults, decoded.seat) == (3, 3)


def test_url_carries_currency_and_tfs():
    url = build_url(LegSpec("2026-09-15", ("SFO",), ("JFK",)), currency="EUR")
    assert "curr=EUR" in url and f"tfs={KNOWN_GOOD}" in url


@pytest.mark.parametrize(
    "kwargs",
    [{"seat": "sleeper"}, {"adults": 0}],
)
def test_rejects_invalid_input(kwargs):
    with pytest.raises(ValueError):
        build_tfs(LegSpec("2026-09-15", ("SFO",), ("JFK",)), **kwargs)


def test_rejects_empty_airport_list():
    with pytest.raises(ValueError):
        LegSpec("2026-09-15", (), ("JFK",))
