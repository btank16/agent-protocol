"""Resolve a city to the airports worth flying from, and remember the answer.

The curated mapping lives in data/airports/<city-slug>.md, which is git-tracked
plain text and the source of truth. The database is a derived index seeded from
it, so deleting var/ never loses curation and a fresh clone starts pre-populated.
"""

from __future__ import annotations

import csv
import io
import math
import re
import sqlite3
from dataclasses import dataclass, asdict
from datetime import date
from pathlib import Path

from curl_cffi import requests

from . import paths

OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"

# Airports too small to matter for scheduled passenger travel.
USEFUL_TYPES = {"large_airport", "medium_airport"}

DEFAULT_RADIUS_KM = 120.0


@dataclass
class AirportRecord:
    iata: str
    name: str
    municipality: str
    lat: float
    lon: float
    airport_type: str
    distance_km: float = 0.0
    viable: bool = True
    reason: str = ""
    tz: str | None = None


def slugify(city: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", city.strip().lower()).strip("-")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(a))


# --------------------------------------------------------------------------
# Upstream dataset
# --------------------------------------------------------------------------


def _download_airports() -> list[dict]:
    """Fetch the OurAirports CSV and keep only scheduled passenger airports.

    The download is ~12 MB but is never persisted: we extract the useful subset
    into memory, and the caller writes only curated results to disk. Steady-state
    cost on disk is zero rather than 12 MB.
    """
    response = requests.get(OURAIRPORTS_URL, impersonate="chrome", timeout=120)
    response.raise_for_status()
    rows = []
    for row in csv.DictReader(io.StringIO(response.text)):
        if row["type"] not in USEFUL_TYPES:
            continue
        if row["scheduled_service"] != "yes":
            continue
        if not row["iata_code"]:
            continue
        rows.append(row)
    return rows


def _cached_airports() -> list[dict]:
    """Small derived cache of the subset, refreshed when older than 30 days."""
    cache = paths.var_dir() / "airports-subset.csv"
    if cache.exists():
        age_days = (date.today() - date.fromtimestamp(cache.stat().st_mtime)).days
        if age_days < 30:
            with cache.open() as handle:
                return list(csv.DictReader(handle))

    rows = _download_airports()
    if rows:
        with cache.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    return rows


def find_airports_near(
    city: str,
    *,
    radius_km: float = DEFAULT_RADIUS_KM,
    country: str | None = None,
) -> list[AirportRecord]:
    """Candidate airports around a city, nearest first.

    The city is located by matching the municipality of a known airport, which
    avoids a geocoding dependency and is reliable for anywhere you can fly to.
    """
    rows = _cached_airports()
    target = city.strip().lower()

    anchors = [
        row
        for row in rows
        if row["municipality"].strip().lower() == target
        and (country is None or row["iso_country"] == country)
    ]
    if not anchors:
        anchors = [
            row
            for row in rows
            if target in row["municipality"].strip().lower()
            or target in row["name"].strip().lower()
        ]
    if not anchors:
        raise LookupError(
            f"could not locate {city!r} in the airport dataset; "
            "try a nearby larger city or pass explicit IATA codes"
        )

    anchors.sort(key=lambda r: (r["type"] != "large_airport", r["name"]))
    anchor = anchors[0]
    lat, lon = float(anchor["latitude_deg"]), float(anchor["longitude_deg"])

    found: list[AirportRecord] = []
    for row in rows:
        distance = haversine_km(lat, lon, float(row["latitude_deg"]), float(row["longitude_deg"]))
        if distance > radius_km:
            continue
        if country and row["iso_country"] != country:
            continue
        found.append(
            AirportRecord(
                iata=row["iata_code"],
                name=row["name"],
                municipality=row["municipality"],
                lat=float(row["latitude_deg"]),
                lon=float(row["longitude_deg"]),
                airport_type=row["type"],
                distance_km=round(distance, 1),
            )
        )
    found.sort(key=lambda a: a.distance_km)
    return found


_NOISE_TOKENS = {"airport", "international", "intl", "regional", "municipal", "field", "the"}


def _name_tokens(name: str) -> frozenset[str]:
    cleaned = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    return frozenset(t for t in cleaned.split() if t and t not in _NOISE_TOKENS)


class NameResolver:
    """Map the airport names Google prints to IATA codes.

    Built from the whole airport dataset rather than the curated cities, because
    layover airports are arbitrary — a SFO->JFK itinerary can connect through
    ATL or DEN, which no city curation would ever contain.

    Google and OurAirports also disagree on wording ("San Jose Mineta
    International Airport" vs "Norman Y. Mineta San Jose International Airport"),
    so exact matching alone leaves gaps. Fall back to token overlap.
    """

    def __init__(self, rows: list[dict] | None = None) -> None:
        rows = rows if rows is not None else _cached_airports()
        self._exact: dict[str, str] = {}
        self._tokens: list[tuple[frozenset[str], str, bool]] = []
        for row in rows:
            iata, name = row["iata_code"], row["name"]
            self._exact.setdefault(name, iata)
            self._tokens.append((_name_tokens(name), iata, row["type"] == "large_airport"))
        self._cache: dict[tuple[str, frozenset[str]], str | None] = {}

    def resolve(self, name: str, *, restrict_to: frozenset[str] | None = None) -> str | None:
        """Resolve a printed airport name to IATA.

        `restrict_to` limits the answer to a known candidate set — used for the
        origin and destination, where we already know exactly which airports we
        searched, making the result exact instead of inferred.
        """
        key = (name, restrict_to or frozenset())
        if key in self._cache:
            return self._cache[key]

        found = self._exact.get(name)
        if found is not None and restrict_to and found not in restrict_to:
            found = None

        if found is None:
            target = _name_tokens(name)
            if target:
                # Score by how much of the *query* is covered, not by Jaccard.
                # Jaccard rewards short candidate names: "San Jose Airport" (SJI,
                # Philippines) beat "Norman Y. Mineta San Jose International
                # Airport" (SJC) for the query "San Jose Mineta International
                # Airport", because the correct answer's extra words counted
                # against it. Coverage of the query's distinctive tokens is the
                # signal that actually matters; extra words are only a tiebreak.
                best: tuple[float, int, int, str] | None = None
                for tokens, iata, is_large in self._tokens:
                    if not tokens or (restrict_to and iata not in restrict_to):
                        continue
                    overlap = len(target & tokens)
                    if not overlap:
                        continue
                    coverage = overlap / len(target)
                    candidate = (coverage, int(is_large), -len(tokens - target), iata)
                    if best is None or candidate > best:
                        best = candidate
                if best is not None and best[0] >= 0.6:
                    found = best[3]

        self._cache[key] = found
        return found


def attach_timezones(records: list[AirportRecord]) -> list[AirportRecord]:
    """Resolve each airport's tz so stored timestamps are unambiguous."""
    from timezonefinder import TimezoneFinder

    finder = TimezoneFinder()
    for record in records:
        record.tz = finder.timezone_at(lat=record.lat, lng=record.lon)
    return records


# --------------------------------------------------------------------------
# Tracked markdown: the source of truth
# --------------------------------------------------------------------------

_ROW_RE = re.compile(
    r"^\|\s*(?P<iata>[A-Z]{3})\s*\|\s*(?P<name>[^|]+?)\s*\|\s*(?P<municipality>[^|]*?)\s*\|"
    r"\s*(?P<distance>[\d.]+)\s*\|\s*(?P<type>[a-z_]+)\s*\|\s*(?P<tz>[^|]*?)\s*\|"
    r"\s*(?P<viable>yes|no)\s*\|\s*(?P<reason>[^|]*?)\s*\|\s*(?P<lat>-?[\d.]+)\s*\|"
    r"\s*(?P<lon>-?[\d.]+)\s*\|$",
    re.MULTILINE,
)


def memory_path(city: str) -> Path:
    return paths.airports_dir() / f"{slugify(city)}.md"


def write_city_memory(city: str, records: list[AirportRecord]) -> Path:
    """Write the curated mapping as reviewable markdown.

    This is the durable artifact — a pull request shows 'added SWF to New York'
    in plain text rather than an opaque binary diff.
    """
    path = memory_path(city)
    lines = [
        f"# Airports for {city}",
        "",
        f"Curated {date.today().isoformat()}. Source of truth for the `{slugify(city)}` city key;",
        "the database is seeded from this file on startup.",
        "",
        "| IATA | Name | City | km | Type | TZ | Viable | Reason | Lat | Lon |",
        "|------|------|------|----|------|----|--------|--------|-----|-----|",
    ]
    for record in records:
        lines.append(
            f"| {record.iata} | {record.name} | {record.municipality} | {record.distance_km} | "
            f"{record.airport_type} | {record.tz or ''} | {'yes' if record.viable else 'no'} | "
            f"{record.reason} | {record.lat} | {record.lon} |"
        )
    lines.append("")
    path.write_text("\n".join(lines))
    return path


def read_city_memory(path: Path) -> tuple[str, list[AirportRecord]]:
    text = path.read_text()
    heading = re.search(r"^# Airports for (.+)$", text, re.MULTILINE)
    city = heading.group(1).strip() if heading else path.stem
    records = [
        AirportRecord(
            iata=m.group("iata"),
            name=m.group("name"),
            municipality=m.group("municipality"),
            lat=float(m.group("lat")),
            lon=float(m.group("lon")),
            airport_type=m.group("type"),
            distance_km=float(m.group("distance")),
            viable=m.group("viable") == "yes",
            reason=m.group("reason"),
            tz=m.group("tz") or None,
        )
        for m in _ROW_RE.finditer(text)
    ]
    return city, records


def seed_from_memory(conn: sqlite3.Connection) -> int:
    """Reconcile the database against the tracked city files. Called at startup.

    This is a reconcile rather than an insert: rows whose markdown no longer
    exists are dropped, and stale rows within a city are removed. Without that,
    the derived index would outlive its source — deleting a city file would not
    actually forget the city, and the database would quietly stop matching the
    thing that is supposed to be authoritative.
    """
    from .db import seed_city_airports

    payload = []
    seen: dict[str, set[str]] = {}
    for path in sorted(paths.airports_dir().glob("*.md")):
        city, records = read_city_memory(path)
        city_key = slugify(city)
        seen.setdefault(city_key, set())
        for record in records:
            row = asdict(record)
            row["city_key"] = city_key
            row["viable"] = int(record.viable)
            row["curated_at"] = date.today().isoformat()
            payload.append(row)
            seen[city_key].add(record.iata)

    if seen:
        placeholders = ",".join("?" * len(seen))
        conn.execute(
            f"DELETE FROM city_airports WHERE city_key NOT IN ({placeholders})",
            tuple(seen),
        )
        for city_key, codes in seen.items():
            code_slots = ",".join("?" * len(codes))
            conn.execute(
                f"DELETE FROM city_airports WHERE city_key = ? AND iata NOT IN ({code_slots})",
                (city_key, *codes),
            )
    else:
        conn.execute("DELETE FROM city_airports")
    conn.commit()

    if payload:
        seed_city_airports(conn, payload)
    return len(payload)
