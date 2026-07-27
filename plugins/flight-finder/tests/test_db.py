"""Storage and retention. The disk-reclaim tests are the point of this file."""

from datetime import date, datetime, timedelta, timezone

import pytest

from flight_finder import db, paths
from flight_finder.models import FlightOffer, Layover


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("FLIGHT_FINDER_VAR_DIR", str(tmp_path))
    connection = db.connect(tmp_path / "test.db")
    yield connection
    connection.close()


def make_offer(index: int = 0, *, stops: int = 1, raw: str = "x" * 200) -> FlightOffer:
    return FlightOffer(
        direction="outbound",
        search_date=date(2026, 9, 15),
        origin_name="San Francisco International Airport",
        origin_iata="SFO",
        dest_name="John F. Kennedy International Airport",
        dest_iata="JFK",
        depart_local=datetime(2026, 9, 15, 6, index % 60),
        arrive_local=datetime(2026, 9, 15, 14, index % 60),
        duration_min=300 + index,
        stops=stops,
        airline="Alaska",
        price=200.0 + index,
        layovers=[Layover(seq=1, airport_name="Atlanta", airport_iata="ATL", minutes=217)]
        if stops
        else [],
        raw_label=raw,
    )


def test_fresh_database_self_initializes(tmp_path, monkeypatch):
    """A clone with no var/ must produce a working database from tracked schema."""
    monkeypatch.setenv("FLIGHT_FINDER_VAR_DIR", str(tmp_path))
    target = tmp_path / "new.db"
    assert not target.exists()
    connection = db.connect(target)
    tables = {
        row[0]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"runs", "flights", "layovers", "city_airports"} <= tables


def test_auto_vacuum_is_enabled(conn):
    """Without this, DELETE never returns disk to the OS and the file only grows."""
    assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 1


def test_foreign_keys_are_enforced(conn):
    """ON DELETE CASCADE is inert unless this pragma is on for the connection."""
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_connect_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("FLIGHT_FINDER_VAR_DIR", str(tmp_path))
    target = tmp_path / "twice.db"
    db.connect(target).close()
    connection = db.connect(target)  # replaying the schema must not error
    assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


def test_insert_stores_flights_and_layovers(conn):
    run_id = db.create_run(conn, {"origin_city": "San Francisco"})
    db.insert_offers(conn, run_id, [make_offer(i) for i in range(5)])
    assert conn.execute("SELECT COUNT(*) FROM flights").fetchone()[0] == 5
    assert conn.execute("SELECT COUNT(*) FROM layovers").fetchone()[0] == 5


def test_prune_by_age_removes_stale_runs(conn):
    old = db.create_run(conn, {})
    fresh = db.create_run(conn, {})
    conn.execute(
        "UPDATE runs SET created_at = ? WHERE run_id = ?",
        ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(), old),
    )
    conn.commit()
    db.prune(conn, days=7, max_runs=100)
    remaining = {row[0] for row in conn.execute("SELECT run_id FROM runs")}
    assert remaining == {fresh}


def test_prune_cascades_to_flights_and_layovers(conn):
    run_id = db.create_run(conn, {})
    db.insert_offers(conn, run_id, [make_offer(i) for i in range(10)])
    conn.execute(
        "UPDATE runs SET created_at = ?",
        ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),),
    )
    conn.commit()
    db.prune(conn, days=7, max_runs=100)
    assert conn.execute("SELECT COUNT(*) FROM flights").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM layovers").fetchone()[0] == 0


def test_no_orphaned_layovers(conn):
    """A silent leak: rows unreachable by any query that nothing ever cleans up."""
    run_id = db.create_run(conn, {})
    db.insert_offers(conn, run_id, [make_offer(i) for i in range(10)])
    conn.execute(
        "UPDATE runs SET created_at = ?",
        ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),),
    )
    conn.commit()
    db.prune(conn, days=7, max_runs=100)
    orphans = conn.execute(
        "SELECT COUNT(*) FROM layovers WHERE flight_id NOT IN (SELECT flight_id FROM flights)"
    ).fetchone()[0]
    assert orphans == 0


def test_prune_by_run_count(conn):
    """A burst of searches in one day must not balloon the file."""
    for _ in range(60):
        db.create_run(conn, {})
    db.prune(conn, days=3650, max_runs=50)
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 50


def test_prune_actually_reclaims_disk(tmp_path, monkeypatch):
    """Assert on BYTES, not rows.

    A delete-only implementation passes every row-count test above and still
    leaks disk forever, because SQLite keeps the file at its high-water mark
    unless auto_vacuum is on. This is the test that catches that.
    """
    monkeypatch.setenv("FLIGHT_FINDER_VAR_DIR", str(tmp_path))
    target = tmp_path / "size.db"
    connection = db.connect(target)

    old_run = db.create_run(connection, {})
    connection.execute(
        "UPDATE runs SET created_at = ? WHERE run_id = ?",
        ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(), old_run),
    )
    db.insert_offers(connection, old_run, [make_offer(i) for i in range(400)])
    connection.commit()
    before = target.stat().st_size

    db.prune(connection, days=7, max_runs=100)
    connection.commit()
    after = target.stat().st_size

    assert after < before, f"file did not shrink: {before} -> {after} bytes"


def test_purge_keeps_curated_airports(conn):
    db.seed_city_airports(
        conn,
        [
            {
                "city_key": "new-york", "iata": "JFK", "name": "JFK", "municipality": "New York",
                "lat": 40.6, "lon": -73.7, "airport_type": "large_airport", "distance_km": 0.0,
                "viable": 1, "reason": "", "tz": "America/New_York", "curated_at": "2026-07-27",
            }
        ],
    )
    run_id = db.create_run(conn, {})
    db.insert_offers(conn, run_id, [make_offer()])

    db.purge(conn)

    assert conn.execute("SELECT COUNT(*) FROM flights").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM city_airports").fetchone()[0] == 1
