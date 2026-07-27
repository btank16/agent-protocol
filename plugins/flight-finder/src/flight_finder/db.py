"""SQLite storage, seeding, and retention."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import paths
from .models import FlightOffer


def connect(db_file: Path | None = None) -> sqlite3.Connection:
    """Open the database, applying the schema if needed.

    A fresh clone has no var/ directory at all, so this is the path that makes
    the plugin work out of the box: the schema comes from tracked text, then
    seed_city_airports() repopulates curated mappings from tracked markdown.
    """
    db_file = db_file or paths.db_path()
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    # SQLite leaves foreign keys off by default; ON DELETE CASCADE is inert
    # without this, and pruning would orphan layover rows permanently.
    conn.execute("PRAGMA foreign_keys = ON")
    # Safe to replay on an existing database: every DDL statement is IF NOT
    # EXISTS, and re-declaring auto_vacuum once tables exist is a documented
    # no-op rather than an error.
    conn.executescript(paths.schema_path().read_text())
    conn.commit()
    return conn


# --------------------------------------------------------------------------
# Long-term: curated city -> airport mappings
# --------------------------------------------------------------------------


def seed_city_airports(conn: sqlite3.Connection, records: Iterable[dict]) -> int:
    """Upsert curated airports. Called at startup with the tracked markdown."""
    rows = list(records)
    conn.executemany(
        """
        INSERT INTO city_airports
            (city_key, iata, name, municipality, lat, lon, airport_type,
             distance_km, viable, reason, tz, curated_at)
        VALUES
            (:city_key, :iata, :name, :municipality, :lat, :lon, :airport_type,
             :distance_km, :viable, :reason, :tz, :curated_at)
        ON CONFLICT(city_key, iata) DO UPDATE SET
            name=excluded.name, municipality=excluded.municipality,
            lat=excluded.lat, lon=excluded.lon, airport_type=excluded.airport_type,
            distance_km=excluded.distance_km, viable=excluded.viable,
            reason=excluded.reason, tz=excluded.tz, curated_at=excluded.curated_at
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def get_city_airports(conn: sqlite3.Connection, city_key: str, *, viable_only: bool = True) -> list[sqlite3.Row]:
    sql = "SELECT * FROM city_airports WHERE city_key = ?"
    if viable_only:
        sql += " AND viable = 1"
    sql += " ORDER BY distance_km"
    return conn.execute(sql, (city_key,)).fetchall()


# --------------------------------------------------------------------------
# Short-term: runs and fare results
# --------------------------------------------------------------------------


def create_run(conn: sqlite3.Connection, criteria: dict) -> str:
    run_id = uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO runs (run_id, created_at, criteria_json) VALUES (?, ?, ?)",
        (run_id, datetime.now(timezone.utc).isoformat(), json.dumps(criteria, default=str)),
    )
    conn.commit()
    return run_id


def insert_offers(conn: sqlite3.Connection, run_id: str, offers: Sequence[FlightOffer]) -> int:
    """Store every offer found, not just the good ones."""
    inserted = 0
    for offer in offers:
        cursor = conn.execute(
            """
            INSERT INTO flights
                (run_id, direction, search_date, origin_iata, origin_name,
                 dest_iata, dest_name, depart_local, arrive_local, depart_utc,
                 arrive_utc, duration_min, stops, airline, price, currency,
                 arrives_next_day, source, raw_label)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                run_id,
                offer.direction,
                offer.search_date.isoformat(),
                offer.origin_iata,
                offer.origin_name,
                offer.dest_iata,
                offer.dest_name,
                offer.depart_local.isoformat(),
                offer.arrive_local.isoformat(),
                offer.depart_utc.isoformat() if offer.depart_utc else None,
                offer.arrive_utc.isoformat() if offer.arrive_utc else None,
                offer.duration_min,
                offer.stops,
                offer.airline,
                offer.price,
                offer.currency,
                int(offer.arrives_next_day),
                offer.source,
                offer.raw_label,
            ),
        )
        flight_id = cursor.lastrowid
        if offer.layovers:
            conn.executemany(
                """
                INSERT OR REPLACE INTO layovers
                    (flight_id, seq, airport_name, airport_iata, city, minutes)
                VALUES (?,?,?,?,?,?)
                """,
                [
                    (flight_id, l.seq, l.airport_name, l.airport_iata, l.city, l.minutes)
                    for l in offer.layovers
                ],
            )
        inserted += 1
    conn.commit()
    return inserted


# --------------------------------------------------------------------------
# Retention
# --------------------------------------------------------------------------


def prune(
    conn: sqlite3.Connection,
    *,
    days: int | None = None,
    max_runs: int | None = None,
) -> int:
    """Delete stale runs. Cascades to flights and layovers.

    Two independent bounds, whichever bites first: age, and a cap on the number
    of retained runs so many searches in a single day cannot balloon the file.
    Runs automatically at the start of every search, so there is no cron job and
    no command the user has to remember.
    """
    days = paths.retention_days() if days is None else days
    max_runs = paths.retention_runs() if max_runs is None else max_runs

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    cursor = conn.execute("DELETE FROM runs WHERE created_at < ?", (cutoff,))
    removed = cursor.rowcount or 0

    cursor = conn.execute(
        """
        DELETE FROM runs WHERE run_id NOT IN (
            SELECT run_id FROM runs ORDER BY created_at DESC LIMIT ?
        )
        """,
        (max_runs,),
    )
    removed += cursor.rowcount or 0
    conn.commit()
    return removed


def purge(conn: sqlite3.Connection) -> int:
    """Delete all fare data immediately, keeping curated airports."""
    cursor = conn.execute("DELETE FROM runs")
    conn.commit()
    return cursor.rowcount or 0


def stats(conn: sqlite3.Connection) -> dict:
    db_file = paths.db_path()
    return {
        "db_bytes": db_file.stat().st_size if db_file.exists() else 0,
        "runs": conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0],
        "flights": conn.execute("SELECT COUNT(*) FROM flights").fetchone()[0],
        "layovers": conn.execute("SELECT COUNT(*) FROM layovers").fetchone()[0],
        "cities": conn.execute("SELECT COUNT(DISTINCT city_key) FROM city_airports").fetchone()[0],
    }
