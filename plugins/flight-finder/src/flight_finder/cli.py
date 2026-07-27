"""Command line interface. The skill drives these commands."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from . import airports as airports_mod
from . import db, paths
from .fetch import search_all
from .models import FlightOffer
from .rank import Criteria, TimeConstraint, rank_run
from .tfs import LegSpec

app = typer.Typer(add_completion=False, help="Find flights and rank them by stops, then duration.")
console = Console()


def _open_db():
    """Open the database and seed curated airports from tracked markdown."""
    conn = db.connect()
    airports_mod.seed_from_memory(conn)
    return conn


def _resolve_iata(offers: list[FlightOffer], searched: frozenset[str]) -> None:
    """Attach IATA codes to the airport names Google prints.

    Origin and destination are restricted to the codes we actually searched, so
    they resolve exactly. Layovers can be any airport on earth and fall back to
    name matching against the full dataset.
    """
    resolver = airports_mod.NameResolver()
    for offer in offers:
        offer.origin_iata = resolver.resolve(offer.origin_name, restrict_to=searched)
        offer.dest_iata = resolver.resolve(offer.dest_name, restrict_to=searched)
        for layover in offer.layovers:
            layover.airport_iata = resolver.resolve(layover.airport_name)


@app.command()
def airports(
    city: str = typer.Argument(..., help="City to resolve, e.g. 'New York'"),
    radius_km: float = typer.Option(airports_mod.DEFAULT_RADIUS_KM, help="Search radius"),
    country: Optional[str] = typer.Option(None, help="ISO country code to disambiguate"),
    exclude: str = typer.Option("", help="Comma-separated IATA codes to mark not viable"),
    refresh: bool = typer.Option(False, "--refresh", help="Re-discover even if already curated"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON"),
):
    """Resolve a city to nearby airports and remember the result.

    Checks the curated store first; only touches the network on a miss.
    """
    conn = _open_db()
    city_key = airports_mod.slugify(city)
    cached = db.get_city_airports(conn, city_key, viable_only=False)
    # An explicit curation request must re-curate rather than replay the cache,
    # otherwise --exclude would be silently ignored for a known city.
    if refresh or exclude:
        cached = []

    if cached:
        records = [
            airports_mod.AirportRecord(
                iata=row["iata"], name=row["name"], municipality=row["municipality"] or "",
                lat=row["lat"], lon=row["lon"], airport_type=row["airport_type"],
                distance_km=row["distance_km"], viable=bool(row["viable"]),
                reason=row["reason"] or "", tz=row["tz"],
            )
            for row in cached
        ]
        source = "memory"
    else:
        records = airports_mod.find_airports_near(city, radius_km=radius_km, country=country)
        airports_mod.attach_timezones(records)
        excluded = {code.strip().upper() for code in exclude.split(",") if code.strip()}
        for record in records:
            if record.iata in excluded:
                record.viable = False
                record.reason = "excluded"
        path = airports_mod.write_city_memory(city, records)
        airports_mod.seed_from_memory(conn)
        source = f"discovered -> {path.relative_to(paths.PLUGIN_ROOT)}"

    if json_out:
        typer.echo(json.dumps({
            "city": city, "city_key": city_key, "source": source,
            "airports": [vars(r) for r in records],
        }, indent=2))
        return

    table = Table(title=f"Airports for {city}  ({source})")
    for column in ("IATA", "Name", "km", "Type", "TZ", "Viable"):
        table.add_column(column)
    for record in records:
        table.add_row(
            record.iata, record.name[:40], f"{record.distance_km:.0f}",
            record.airport_type.replace("_airport", ""), record.tz or "",
            "yes" if record.viable else "no",
        )
    console.print(table)


@app.command()
def search(
    origin: str = typer.Option(..., "--from", help="Origin city"),
    destination: str = typer.Option(..., "--to", help="Destination city"),
    outbound: str = typer.Option(..., "--out", help="Comma-separated outbound dates (YYYY-MM-DD)"),
    returning: str = typer.Option("", "--ret", help="Comma-separated return dates"),
    adults: int = typer.Option(1),
    seat: str = typer.Option("economy"),
    currency: str = typer.Option("USD"),
    keep_raw: bool = typer.Option(True, "--raw/--no-raw", help="Store the source aria-label"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Search every date one-way in both directions and store every result."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    conn = _open_db()

    # Retention runs here, at the start of every search, so there is no cron job
    # and no cleanup command the user has to remember.
    pruned = db.prune(conn)
    if pruned:
        console.print(f"[dim]pruned {pruned} stale run(s)[/dim]")

    outbound_dates = [d.strip() for d in outbound.split(",") if d.strip()]
    return_dates = [d.strip() for d in returning.split(",") if d.strip()]

    origin_airports = db.get_city_airports(conn, airports_mod.slugify(origin))
    dest_airports = db.get_city_airports(conn, airports_mod.slugify(destination))
    if not origin_airports:
        raise typer.BadParameter(f"no curated airports for {origin!r}; run: flight-finder airports {origin!r}")
    if not dest_airports:
        raise typer.BadParameter(f"no curated airports for {destination!r}; run: flight-finder airports {destination!r}")

    origin_codes = tuple(row["iata"] for row in origin_airports)
    dest_codes = tuple(row["iata"] for row in dest_airports)

    # One request per date per direction: the origin x destination matrix rides
    # along inside a single tfs, so airport count does not multiply requests.
    legs = [(LegSpec(day, origin_codes, dest_codes), "outbound") for day in outbound_dates]
    legs += [(LegSpec(day, dest_codes, origin_codes), "return") for day in return_dates]

    console.print(
        f"[bold]{len(legs)}[/bold] request(s): "
        f"{'/'.join(origin_codes)} <-> {'/'.join(dest_codes)}"
    )

    def progress(leg, direction, count):
        console.print(f"  [green]OK[/green] {direction:8} {leg.date}  {count:>3} offers")

    offers = search_all(
        legs, adults=adults, seat=seat, currency=currency,
        keep_raw=keep_raw, progress=progress,
    )
    _resolve_iata(offers, frozenset(origin_codes) | frozenset(dest_codes))

    criteria = {
        "origin_city": origin, "dest_city": destination,
        "outbound_dates": outbound_dates, "return_dates": return_dates,
        "adults": adults, "seat": seat, "currency": currency,
    }
    run_id = db.create_run(conn, criteria)
    stored = db.insert_offers(conn, run_id, offers)

    if json_out:
        typer.echo(json.dumps({"run_id": run_id, "stored": stored}, indent=2))
    else:
        console.print(f"\nrun [bold]{run_id}[/bold] — stored {stored} offers")
        console.print(f"[dim]rank with: flight-finder rank {run_id}[/dim]")


@app.command()
def rank(
    run_id: str = typer.Argument(..., help="Run to rank, from `search`"),
    limit: int = typer.Option(3, help="Options per date per direction"),
    depart_after: Optional[str] = typer.Option(None, help="HH:MM"),
    depart_before: Optional[str] = typer.Option(None, help="HH:MM"),
    arrive_after: Optional[str] = typer.Option(None, help="HH:MM"),
    arrive_before: Optional[str] = typer.Option(None, help="HH:MM"),
    max_stops: Optional[int] = typer.Option(None),
    no_red_eye: bool = typer.Option(False, help="Exclude flights arriving the next day"),
    constraints_json: Optional[str] = typer.Option(
        None, "--constraints", help='Per-date constraints, e.g. \'{"2026-09-15":{"depart_after":"09:00"}}\''
    ),
    json_out: bool = typer.Option(False, "--json"),
):
    """Rank a stored run by fewest stops, then shortest travel time."""
    conn = _open_db()
    row = conn.execute("SELECT criteria_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise typer.BadParameter(f"unknown run {run_id!r}")
    stored = json.loads(row["criteria_json"])

    per_date = {}
    if constraints_json:
        per_date = {day: TimeConstraint(**spec) for day, spec in json.loads(constraints_json).items()}
    blanket = TimeConstraint(
        depart_after=depart_after, depart_before=depart_before,
        arrive_after=arrive_after, arrive_before=arrive_before,
        max_stops=max_stops, no_red_eye=no_red_eye,
    )
    per_date.setdefault("*", blanket)

    criteria = Criteria(
        origin_city=stored["origin_city"], dest_city=stored["dest_city"],
        outbound_dates=stored["outbound_dates"], return_dates=stored["return_dates"],
        currency=stored.get("currency", "USD"), constraints=per_date,
    )
    results = rank_run(conn, run_id, criteria, limit=limit)

    if json_out:
        typer.echo(json.dumps(
            {d: {day: [dict(r) for r in rows] for day, rows in days.items()}
             for d, days in results.items()},
            indent=2, default=str,
        ))
        return

    currency = criteria.currency
    for direction in ("outbound", "return"):
        for day, rows in results[direction].items():
            label = f"{criteria.origin_city} -> {criteria.dest_city}" if direction == "outbound" \
                else f"{criteria.dest_city} -> {criteria.origin_city}"
            table = Table(title=f"{direction.upper()}  {day}   {label}", pad_edge=False, padding=(0, 1))
            table.add_column("Route", no_wrap=True)
            table.add_column("Dep", no_wrap=True)
            table.add_column("Arr", no_wrap=True)
            table.add_column("Stops", no_wrap=True)
            table.add_column("Time", no_wrap=True)
            table.add_column("Layovers")
            table.add_column("Airline")
            table.add_column(currency, justify="right", no_wrap=True)
            if not rows:
                console.print(f"[yellow]No flights match the constraints for {day} ({direction}).[/yellow]")
                continue
            for r in rows:
                depart = datetime.fromisoformat(r["depart_local"])
                arrive = datetime.fromisoformat(r["arrive_local"])
                arrive_text = arrive.strftime("%H:%M")
                if r["arrives_next_day"]:
                    arrive_text += f" (+{(arrive.date() - depart.date()).days}d)"
                hours, minutes = divmod(r["duration_min"], 60)
                table.add_row(
                    f"{r['origin_iata'] or r['origin_name'][:4]}→{r['dest_iata'] or r['dest_name'][:4]}",
                    depart.strftime("%H:%M"), arrive_text,
                    "0" if r["stops"] == 0 else str(r["stops"]),
                    f"{hours}h{minutes:02d}",
                    r["layover_summary"] or "—",
                    (r["airline"] or "")[:18],
                    f"{r['price']:.0f}" if r["price"] is not None else "—",
                )
            console.print(table)


@app.command()
def gc(
    purge: bool = typer.Option(False, "--purge", help="Delete all fare data now"),
    days: Optional[int] = typer.Option(None, help="Override retention days"),
):
    """Prune stale fare data. Runs automatically before every search too."""
    conn = _open_db()
    before = db.stats(conn)
    removed = db.purge(conn) if purge else db.prune(conn, days=days)
    conn.execute("VACUUM")
    after = db.stats(conn)
    console.print(
        f"removed {removed} run(s); "
        f"{before['db_bytes'] / 1024:.0f} KB -> {after['db_bytes'] / 1024:.0f} KB, "
        f"{after['flights']} flights, {after['cities']} cities retained"
    )


@app.command()
def stats():
    """Show what is stored and how much disk it uses."""
    conn = _open_db()
    info = db.stats(conn)
    console.print(f"[bold]{paths.db_path()}[/bold]")
    console.print(f"  size     {info['db_bytes'] / 1024:.0f} KB")
    console.print(f"  runs     {info['runs']}")
    console.print(f"  flights  {info['flights']}")
    console.print(f"  layovers {info['layovers']}")
    console.print(f"  cities   {info['cities']} curated")
    console.print(f"  retention {paths.retention_days()} days / {paths.retention_runs()} runs")


if __name__ == "__main__":
    app()
