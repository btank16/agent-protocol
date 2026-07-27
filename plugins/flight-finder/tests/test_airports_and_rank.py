"""Airport curation round-trip, name resolution, and ranking order."""

from datetime import date, datetime

import pytest

from flight_finder import airports as airports_mod
from flight_finder import db
from flight_finder.airports import AirportRecord, NameResolver, slugify
from flight_finder.models import FlightOffer
from flight_finder.rank import Criteria, TimeConstraint, best_for_day

# A stand-in for the OurAirports subset, shaped like the real CSV rows.
ROWS = [
    {"iata_code": "SJC", "name": "Norman Y. Mineta San Jose International Airport", "type": "large_airport"},
    {"iata_code": "SJI", "name": "San Jose Airport", "type": "medium_airport"},
    {"iata_code": "SFO", "name": "San Francisco International Airport", "type": "large_airport"},
    {"iata_code": "OAK", "name": "Oakland San Francisco Bay Airport", "type": "large_airport"},
    {"iata_code": "ATL", "name": "Hartsfield-Jackson Atlanta International Airport", "type": "large_airport"},
    {"iata_code": "JFK", "name": "John F. Kennedy International Airport", "type": "large_airport"},
]


@pytest.fixture
def resolver():
    return NameResolver(ROWS)


def test_exact_name_resolves(resolver):
    assert resolver.resolve("San Francisco International Airport") == "SFO"


def test_wording_mismatch_resolves_to_the_right_airport(resolver):
    """Google prints a different name than OurAirports records.

    Scoring by Jaccard picked SJI (San Jose, Philippines) here, because the
    correct answer's extra words counted against it. Silently attaching a
    Philippine airport to a Bay Area flight is exactly the kind of corruption
    this test exists to prevent.
    """
    assert resolver.resolve("San Jose Mineta International Airport") == "SJC"


def test_restricting_to_searched_codes_is_exact(resolver):
    assert resolver.resolve("San Jose Mineta International Airport", restrict_to=frozenset({"SJC"})) == "SJC"
    assert resolver.resolve("Hartsfield-Jackson Atlanta International Airport", restrict_to=frozenset({"SFO"})) is None


def test_layover_airports_resolve_outside_curated_cities(resolver):
    """Connections happen anywhere, so resolution cannot depend on curation."""
    assert resolver.resolve("Hartsfield-Jackson Atlanta International Airport") == "ATL"


def test_unknown_name_returns_none(resolver):
    assert resolver.resolve("Totally Fictional Spaceport") is None


def test_city_memory_round_trips(tmp_path, monkeypatch):
    monkeypatch.setenv("FLIGHT_FINDER_DATA_DIR", str(tmp_path))
    records = [
        AirportRecord("JFK", "John F. Kennedy International Airport", "New York",
                      40.639447, -73.779317, "large_airport", 0.0, True, "", "America/New_York"),
        AirportRecord("HPN", "Westchester County Airport", "White Plains",
                      41.067, -73.7076, "medium_airport", 47.9, False, "excluded", "America/New_York"),
    ]
    path = airports_mod.write_city_memory("New York", records)
    city, parsed = airports_mod.read_city_memory(path)

    assert city == "New York"
    assert [r.iata for r in parsed] == ["JFK", "HPN"]
    assert parsed[0].viable is True and parsed[1].viable is False
    assert parsed[1].reason == "excluded"
    assert parsed[0].tz == "America/New_York"


def test_seeding_reconciles_deleted_cities(tmp_path, monkeypatch):
    """Deleting a tracked city file must actually forget the city.

    The database is a derived index. If seeding only inserted, the index would
    outlive its source and keep serving a city whose markdown is gone.
    """
    monkeypatch.setenv("FLIGHT_FINDER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FLIGHT_FINDER_VAR_DIR", str(tmp_path))
    conn = db.connect(tmp_path / "seed.db")

    path = airports_mod.write_city_memory(
        "New York",
        [AirportRecord("JFK", "JFK", "New York", 40.6, -73.7, "large_airport", 0.0, True, "", "America/New_York")],
    )
    airports_mod.seed_from_memory(conn)
    assert db.get_city_airports(conn, "new-york")

    path.unlink()
    airports_mod.seed_from_memory(conn)
    assert not db.get_city_airports(conn, "new-york")


def test_slugify():
    assert slugify("New York") == "new-york"
    assert slugify("  Washington, D.C. ") == "washington-d-c"


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------


def offer(*, stops, duration, depart_hour, price, arrive_hour=None, next_day=False):
    arrive_hour = depart_hour + 5 if arrive_hour is None else arrive_hour
    arrive_day = 16 if next_day else 15
    return FlightOffer(
        direction="outbound",
        search_date=date(2026, 9, 15),
        origin_name="San Francisco International Airport", origin_iata="SFO",
        dest_name="John F. Kennedy International Airport", dest_iata="JFK",
        depart_local=datetime(2026, 9, 15, depart_hour, 0),
        arrive_local=datetime(2026, 9, arrive_day, arrive_hour % 24, 0),
        duration_min=duration, stops=stops, airline="Test Air", price=price,
    )


@pytest.fixture
def ranked_conn(tmp_path, monkeypatch):
    monkeypatch.setenv("FLIGHT_FINDER_VAR_DIR", str(tmp_path))
    conn = db.connect(tmp_path / "rank.db")
    run_id = db.create_run(conn, {})
    db.insert_offers(conn, run_id, [
        offer(stops=1, duration=300, depart_hour=7, price=100),   # fewer minutes, but a stop
        offer(stops=0, duration=400, depart_hour=9, price=500),   # nonstop, slower
        offer(stops=0, duration=350, depart_hour=6, price=300),   # nonstop, fastest
        offer(stops=2, duration=280, depart_hour=8, price=90),
        offer(stops=0, duration=360, depart_hour=22, price=250, arrive_hour=6, next_day=True),
    ])
    return conn, run_id


def test_stops_outrank_duration(ranked_conn):
    """The stated priority: stops first, travel time second — never price first."""
    conn, run_id = ranked_conn
    rows = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                        constraint=TimeConstraint(), limit=10)
    assert [r["stops"] for r in rows] == sorted(r["stops"] for r in rows)
    assert rows[0]["stops"] == 0
    # Among nonstops, the shortest wins, even though a 1-stop flight is quicker.
    nonstop = [r["duration_min"] for r in rows if r["stops"] == 0]
    assert nonstop == sorted(nonstop)
    assert rows[0]["duration_min"] == 350


def test_depart_after_filters(ranked_conn):
    conn, run_id = ranked_conn
    rows = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                        constraint=TimeConstraint(depart_after="08:00"), limit=10)
    assert rows
    assert all(datetime.fromisoformat(r["depart_local"]).hour >= 8 for r in rows)


def test_max_stops_filters(ranked_conn):
    conn, run_id = ranked_conn
    rows = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                        constraint=TimeConstraint(max_stops=0), limit=10)
    assert rows and all(r["stops"] == 0 for r in rows)


def test_no_red_eye_excludes_next_day_arrivals(ranked_conn):
    conn, run_id = ranked_conn
    rows = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                        constraint=TimeConstraint(no_red_eye=True), limit=10)
    assert rows and all(r["arrives_next_day"] == 0 for r in rows)


def test_constrained_result_is_a_subset(ranked_conn):
    conn, run_id = ranked_conn
    everything = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                              constraint=TimeConstraint(), limit=50)
    narrowed = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                            constraint=TimeConstraint(depart_after="08:00", max_stops=1), limit=50)
    assert {r["flight_id"] for r in narrowed} <= {r["flight_id"] for r in everything}
    assert len(narrowed) < len(everything)


def test_impossible_constraints_return_nothing(ranked_conn):
    conn, run_id = ranked_conn
    rows = best_for_day(conn, run_id, direction="outbound", day="2026-09-15",
                        constraint=TimeConstraint(depart_after="23:59", arrive_before="00:01"), limit=10)
    assert rows == []


def test_criteria_falls_back_to_wildcard_constraint():
    criteria = Criteria(
        origin_city="San Francisco", dest_city="New York",
        outbound_dates=["2026-09-15"],
        constraints={"*": TimeConstraint(max_stops=1)},
    )
    assert criteria.constraint_for("2026-09-15").max_stops == 1
    assert criteria.constraint_for("2026-12-25").max_stops == 1


def test_per_date_constraint_beats_wildcard():
    criteria = Criteria(
        origin_city="A", dest_city="B", outbound_dates=["2026-09-15"],
        constraints={"*": TimeConstraint(max_stops=1),
                     "2026-09-15": TimeConstraint(max_stops=0)},
    )
    assert criteria.constraint_for("2026-09-15").max_stops == 0
