"""Pick the best flights: fewest stops first, then shortest travel time."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field


@dataclass
class TimeConstraint:
    """Limits for one travel day. Times are local to the relevant airport."""

    depart_after: str | None = None  # "HH:MM"
    depart_before: str | None = None
    arrive_after: str | None = None
    arrive_before: str | None = None
    max_stops: int | None = None
    no_red_eye: bool = False  # exclude arrivals on a later calendar day


@dataclass
class Criteria:
    origin_city: str
    dest_city: str
    outbound_dates: list[str]
    return_dates: list[str] = field(default_factory=list)
    adults: int = 1
    seat: str = "economy"
    currency: str = "USD"
    # Keyed by ISO date; falls back to the "*" entry when a date has no entry.
    constraints: dict[str, TimeConstraint] = field(default_factory=dict)

    def constraint_for(self, day: str) -> TimeConstraint:
        return self.constraints.get(day) or self.constraints.get("*") or TimeConstraint()


def best_for_day(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    direction: str,
    day: str,
    constraint: TimeConstraint,
    limit: int = 3,
) -> list[sqlite3.Row]:
    """Ranked options for one date and direction.

    Ordering is exactly the stated priority: number of stops first, travel time
    second. Price is already stored on every row, so it comes along for free and
    needs no second lookup.
    """
    sql = [
        """
        SELECT f.*,
               (SELECT GROUP_CONCAT(
                          COALESCE(l.airport_iata, l.airport_name) || ' ' ||
                          (l.minutes / 60) || 'h' || printf('%02d', l.minutes % 60), ', ')
                  FROM (SELECT * FROM layovers WHERE flight_id = f.flight_id ORDER BY seq) l
               ) AS layover_summary
          FROM flights f
         WHERE f.run_id = ? AND f.direction = ? AND f.search_date = ?
        """
    ]
    params: list = [run_id, direction, day]

    # depart_local/arrive_local are ISO strings, so TIME() reads the clock time.
    if constraint.depart_after:
        sql.append("AND TIME(f.depart_local) >= TIME(?)")
        params.append(constraint.depart_after)
    if constraint.depart_before:
        sql.append("AND TIME(f.depart_local) <= TIME(?)")
        params.append(constraint.depart_before)
    if constraint.arrive_after:
        sql.append("AND TIME(f.arrive_local) >= TIME(?)")
        params.append(constraint.arrive_after)
    if constraint.arrive_before:
        sql.append("AND TIME(f.arrive_local) <= TIME(?)")
        params.append(constraint.arrive_before)
    if constraint.max_stops is not None:
        sql.append("AND f.stops <= ?")
        params.append(constraint.max_stops)
    if constraint.no_red_eye:
        sql.append("AND f.arrives_next_day = 0")

    # Dedupe fare brands in SQL so the ranking sees one row per physical flight.
    sql.append(
        """
        GROUP BY f.search_date, f.origin_name, f.dest_name,
                 f.depart_local, f.arrive_local, f.airline, f.stops
        HAVING f.price IS NULL OR f.price = MIN(f.price)
         ORDER BY f.stops ASC, f.duration_min ASC, COALESCE(f.price, 1e9) ASC
         LIMIT ?
        """
    )
    params.append(limit)
    return conn.execute(" ".join(sql), params).fetchall()


def rank_run(
    conn: sqlite3.Connection,
    run_id: str,
    criteria: Criteria,
    *,
    limit: int = 3,
) -> dict[str, dict[str, list[sqlite3.Row]]]:
    """Best options per direction, per date."""
    results: dict[str, dict[str, list[sqlite3.Row]]] = {"outbound": {}, "return": {}}
    for day in criteria.outbound_dates:
        results["outbound"][day] = best_for_day(
            conn, run_id, direction="outbound", day=day,
            constraint=criteria.constraint_for(day), limit=limit,
        )
    for day in criteria.return_dates:
        results["return"][day] = best_for_day(
            conn, run_id, direction="return", day=day,
            constraint=criteria.constraint_for(day), limit=limit,
        )
    return results
