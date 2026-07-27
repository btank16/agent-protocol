---
name: flight-search
description: Find and compare flights for a trip. Use when the user wants to search for flights, compare airfares, find the best flight options between cities, or plan travel dates — including phrases like "find me a flight", "what flights are there", "cheapest way to fly", or when they give departure/return dates and two cities.
---

# Flight search

Find the best flights for a trip by searching every date one-way in both
directions, storing every result, then ranking by fewest stops and shortest
travel time.

All commands run from the plugin directory:

```bash
cd "${CLAUDE_PLUGIN_ROOT}" && uv run flight-finder <command>
```

## Step 1 — Collect the criteria

You need, and should ask for anything missing:

- **Outbound date(s)** — one or several if the user is flexible
- **Return date(s)** — one or several; omit entirely for a one-way trip
- **Departure city** and **destination city**
- **Time constraints** for any travel day (e.g. "must land before 6pm on the
  way out", "nothing before 9am")

Convert relative dates ("next Friday", "the 3rd week of March") to explicit
`YYYY-MM-DD` before searching, and confirm the resolved dates back to the user.
If the user gives a range rather than specific days ("sometime that week"),
ask them to pick the candidate days — every extra date is another request.

## Step 2 — Resolve cities to airports

```bash
uv run flight-finder airports "New York"
```

This checks the curated store first and only hits the network on a miss. On a
miss it lists every airport within 120 km with type, distance, and timezone.

**Curate the list yourself — this is a judgment call, not a lookup.** The raw
dataset includes general-aviation fields that carry no meaningful scheduled
service (Teterboro, Westchester, San Carlos, Buchanan Field). Including them
adds nothing and pollutes the search. Re-run with the ones to drop:

```bash
uv run flight-finder airports "New York" --exclude "HPN,ISP,SWF,TEB,TTN,HVN"
```

Guidance for deciding:

- Keep large airports serving the metro area (JFK, LGA, EWR for New York).
- Keep a medium airport only if it has real commercial service the user would
  plausibly use (BUR for Los Angeles, MDW for Chicago, PDX-adjacent fields
  generally not).
- Drop anything that is primarily private/corporate aviation.
- If unsure, keep it — an airport with no service simply returns no flights.

The result is written to `data/airports/<city>.md`, which is git-tracked and is
the source of truth. **Once a city is curated it is remembered permanently**, so
later trips involving that city skip this step entirely. Mention to the user
when you are reusing a remembered city rather than looking it up.

## Step 3 — Search

```bash
uv run flight-finder search \
  --from "San Francisco" --to "New York" \
  --out 2026-09-15,2026-09-16 --ret 2026-09-22
```

Every date is searched **one-way in each direction** — never as a round trip.
Prices are true one-way fares as a result.

All viable airports ride along inside a single request per date and direction,
so a 3-outbound / 2-return trip is 5 requests regardless of how many airports
each city has. Every flight found is stored, not just the good ones.

Stale fare data is pruned automatically before each search, so there is nothing
to clean up manually.

The command prints a run ID. Pass it to `rank`.

## Step 4 — Rank and report

Apply the user's time constraints here:

```bash
uv run flight-finder rank <run_id> --limit 3 --depart-after 09:00 --no-red-eye
```

Per-day constraints when the days differ:

```bash
uv run flight-finder rank <run_id> \
  --constraints '{"2026-09-15":{"arrive_before":"18:00"},"2026-09-22":{"depart_after":"12:00"}}'
```

Options: `--depart-after`, `--depart-before`, `--arrive-after`,
`--arrive-before`, `--max-stops`, `--no-red-eye`.

Ranking is always **fewest stops first, then shortest travel time** — never
price first. The one-way price of each returned option is included.

When reporting to the user:

- Give the best options for **each date, in each direction**, so they can mix
  and match.
- State the one-way price per leg, and note that outbound + return prices sum to
  the trip cost only if booked as two one-ways.
- Call out layover airports and durations for connecting flights.
- Flag red-eyes and next-day arrivals explicitly.
- If constraints eliminated everything for a date, say so and show what the
  nearest non-matching options were rather than silently returning nothing.

## Troubleshooting

- **"no curated airports for X"** — run step 2 for that city first.
- **Zero results / `EmptyResultsError`** — Google soft rate-limits by returning
  a 200 with the results stripped out. The tool already retries with backoff;
  if it persists, wait a few minutes. Do not hammer it.
- **`RoundTripPriceError`** — a bug, not a transient failure. It means the
  request stopped being one-way and every price would be a round-trip total.
  Report it rather than working around it.
- **Set `SERPAPI_API_KEY`** to enable the fallback data source. Optional; the
  primary path needs no key.

## Housekeeping

```bash
uv run flight-finder stats        # what is stored and how much disk
uv run flight-finder gc           # prune now (also automatic before each search)
uv run flight-finder gc --purge   # delete all fare data, keep curated airports
```

Fare data is kept 7 days and capped at 50 runs. Curated airports are never
pruned. Everything ephemeral lives in `var/`, which is safe to delete outright.
