# flight-finder

Finds flights by searching every date **one-way in both directions**, storing
every result in SQLite, and ranking by **fewest stops, then shortest travel
time** — with the one-way price of each option.

## How it gets flight data

Google Flights encodes an entire search into a base64 protobuf `tfs` URL
parameter. Serialize the query, fetch the URL, and the results come back in the
page's `aria-label` attributes: price, stop count, departure and arrival times,
total duration, and every layover airport with its length.

No API key. No browser automation. No scraping service. One HTTP request per
date per direction.

This matters more than it used to: Amadeus decommissioned its self-service
developer portal on 2026-07-17, so the usual free flight API no longer exists.

### Multiple airports cost nothing extra

The origin and destination fields in the protobuf are *repeated*, so a whole
metro area fits in one request. Searching SFO+OAK+SJC → JFK+LGA+EWR is a single
fetch returning ~84 flights across the pair matrix. Request count scales with
dates, not with airports.

## Install

Requires [uv](https://docs.astral.sh/uv/).

```bash
cd plugins/flight-finder
uv sync
```

## Use

```bash
# 1. Resolve cities to airports (remembered permanently after the first time)
uv run flight-finder airports "San Francisco" --exclude "SQL,CCR,SCK,STS"
uv run flight-finder airports "New York" --exclude "HPN,ISP,SWF,TEB,TTN,HVN"

# 2. Search every date, both directions, one-way
uv run flight-finder search --from "San Francisco" --to "New York" \
    --out 2026-09-15,2026-09-16 --ret 2026-09-22

# 3. Rank under your constraints
uv run flight-finder rank <run_id> --depart-after 09:00 --no-red-eye
```

```
            OUTBOUND  2026-09-15   San Francisco -> New York
┏━━━━━━━━┳━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━┳━━━━━━┳━━━━━━━━━━┳━━━━━━━━━┳━━━━┓
┃Route   ┃ Dep   ┃ Arr         ┃ Stops ┃ Time ┃ Layovers ┃ Airline ┃ USD┃
┡━━━━━━━━╇━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━╇━━━━━━╇━━━━━━━━━━╇━━━━━━━━━╇━━━━┩
│SFO→EWR │ 08:15 │ 16:48       │ 0     │ 5h33 │ —        │ United  │ 212│
│SFO→JFK │ 16:05 │ 00:35 (+1d) │ 0     │ 5h30 │ —        │ Delta   │ 329│
│SJC→EWR │ 07:00 │ 18:24       │ 1     │ 7h24 │ ORD 1h48 │ United  │ 169│
└────────┴───────┴─────────────┴───────┴──────┴──────────┴─────────┴────┘
```

Or just ask Claude: `/find-flights SF to New York Sep 15, back Sep 22, land before 6pm`

## Storage

| Path | Tracked | Contents |
|---|---|---|
| `data/schema.sql` | yes | Tables and pragmas, applied on first run |
| `data/airports/<city>.md` | yes | Curated city → airport mappings |
| `var/flight-finder.db` | **no** | Derived index plus fare results |
| `var/airports-subset.csv` | **no** | Cached slice of the OurAirports dataset |

Git tracks plain text only; the database is derived and rebuildable from it. A
fresh clone self-initializes — the schema is applied and curated airports are
seeded on the first command, so it works out of the box with no setup.

The database is deliberately **not** committed: git stores binaries as a full
copy per revision, so a file touched on every search would accumulate history
that retention pruning could never reclaim. It also holds personal travel
history.

### Disk usage

One full trip search is ~480 rows / ~284 KB. Under the default 7-day retention
that plateaus around 1.9 MB at a search per day, or 9.7 MB at five per day. It
does not grow without bound:

- `PRAGMA auto_vacuum = FULL` returns freed pages to the OS. Without it a plain
  `DELETE` marks pages reusable but never shrinks the file, so the database
  would sit at its all-time high-water mark forever.
- `PRAGMA foreign_keys = ON` plus `ON DELETE CASCADE` means pruning a run takes
  its flights and layovers with it, instead of orphaning rows nothing can reach.
- Pruning runs automatically before every search, bounded by both age (7 days)
  and count (50 runs), so no cron job or remembered command is involved.
- The 12 MB OurAirports download is never persisted in full — only the
  scheduled-service subset is cached.

`rm -rf var/` is a complete reset. The next run rebuilds the schema and re-seeds
curated airports; only stale fares are lost.

Tunable via `FLIGHT_FINDER_RETENTION_DAYS` (`0` = delete right after ranking),
`FLIGHT_FINDER_RETENTION_RUNS`, `FLIGHT_FINDER_VAR_DIR`, `FLIGHT_FINDER_DATA_DIR`.

## Reliability

- **Chrome TLS impersonation** via `curl_cffi`. A plain `requests` call presents
  a trivially detectable TLS fingerprint.
- **Zero-results is treated as retryable.** Google soft rate-limits by returning
  HTTP 200 with the results stripped out rather than an error status — observed
  directly on two back-to-back requests. Retrying only on 5xx/429 would silently
  report "no flights found".
- **Jittered delays** between requests, with exponential backoff on retry.
- **One-way price guard.** If Google ever quotes `round trip total`, parsing
  raises instead of storing wrong prices.
- **SerpApi fallback**, active only when `SERPAPI_API_KEY` is set.
- **`raw_label`** keeps the source text of every row, so a future parser fix can
  re-derive fields without re-fetching. Disable with `--no-raw`.

## Tests

```bash
uv run pytest
```

48 tests, no network — the parser runs against captured pages. The retention
tests assert on **file size in bytes**, not row counts: a delete-only
implementation passes every row-count check and still leaks disk forever.

## Limitations

- Parsing depends on Google's markup. `aria-label` text is more stable than
  class names, but it can change; the fixture tests fail loudly if it does.
- Google returns the best options across a multi-airport matrix and may omit
  weak pairs, so per-pair coverage is not guaranteed to be exhaustive.
- Personal trip planning only. Keep request volume low.
