-- Applied on every startup. CREATE TABLE IF NOT EXISTS means a fresh clone
-- self-initializes and an existing database picks up new tables without a wipe.

-- Return freed pages to the operating system on commit. A plain DELETE in
-- SQLite marks pages reusable but never shrinks the file, so without this the
-- database would sit at its all-time high-water mark forever and retention
-- would reclaim nothing. This MUST be set before the first CREATE TABLE;
-- changing it afterwards requires a full VACUUM.
PRAGMA auto_vacuum = FULL;

-- Deliberately NOT WAL. This is a single-process CLI, so WAL buys nothing, and
-- it would add -wal and -shm sidecar files plus defer writes out of the main
-- file — which both grows the on-disk footprint and makes the database size
-- misleading right after a delete.
PRAGMA journal_mode = DELETE;

-- Long-term: curated city -> airport mappings. Seeded from data/airports/*.md,
-- which is the tracked source of truth; this table is a derived index.
CREATE TABLE IF NOT EXISTS city_airports (
    city_key     TEXT NOT NULL,
    iata         TEXT NOT NULL,
    name         TEXT,
    municipality TEXT,
    lat          REAL,
    lon          REAL,
    airport_type TEXT,
    distance_km  REAL,
    viable       INTEGER NOT NULL DEFAULT 1,
    reason       TEXT,
    tz           TEXT,
    curated_at   TEXT,
    PRIMARY KEY (city_key, iata)
);

-- Short-term: fare results, pruned by age and count.
CREATE TABLE IF NOT EXISTS runs (
    run_id        TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    criteria_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flights (
    flight_id        INTEGER PRIMARY KEY,
    run_id           TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    direction        TEXT NOT NULL,
    search_date      TEXT NOT NULL,
    origin_iata      TEXT,
    origin_name      TEXT NOT NULL,
    dest_iata        TEXT,
    dest_name        TEXT NOT NULL,
    depart_local     TEXT NOT NULL,
    arrive_local     TEXT NOT NULL,
    depart_utc       TEXT,
    arrive_utc       TEXT,
    duration_min     INTEGER NOT NULL,
    stops            INTEGER NOT NULL,
    airline          TEXT NOT NULL,
    price            REAL,
    currency         TEXT NOT NULL DEFAULT 'USD',
    arrives_next_day INTEGER NOT NULL DEFAULT 0,
    source           TEXT NOT NULL DEFAULT 'google',
    raw_label        TEXT
);

-- ON DELETE CASCADE only fires when PRAGMA foreign_keys=ON, which SQLite leaves
-- OFF by default. db.connect() sets it on every connection; without both halves
-- pruning a run would leave layover rows that no query can reach and nothing
-- ever cleans up.
CREATE TABLE IF NOT EXISTS layovers (
    flight_id    INTEGER NOT NULL REFERENCES flights(flight_id) ON DELETE CASCADE,
    seq          INTEGER NOT NULL,
    airport_name TEXT NOT NULL,
    airport_iata TEXT,
    city         TEXT,
    minutes      INTEGER NOT NULL,
    PRIMARY KEY (flight_id, seq)
);

-- Covers the ranking query: filter by run/direction/date, order by stops then duration.
CREATE INDEX IF NOT EXISTS idx_rank
    ON flights(run_id, direction, search_date, stops, duration_min);
CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at);
