# flight-finder — specification

What was decided, why, and what must stay true. The README explains how to use
the plugin; this document records the constraints a future change is not free to
break without a deliberate decision.

Written 2026-07-27, at the initial build.

---

## 1. Scope and requirements

The plugin implements a four-step process. Each step is a contract the
implementation must satisfy.

**Step 1 — Criteria.** Collect from the user: outbound date(s), return date(s),
departure city, destination city, and any time constraints on any travel day.
Multiple dates are first-class — a user with flexible dates supplies several and
each is searched independently.

**Step 2 — Airports.** For both cities, find the airports in and around them.
Which are viable is a judgment call, not a lookup. The resulting city→airport
association is stored in long-term memory so a later search for that city reads
the stored answer rather than repeating the discovery.

**Step 3 — Search.** Search **one-way, in both directions, on each desired
date**. Store *every* flight found — not only the good ones — with: origin
airport, departure time, destination airport, arrival time, number of stops,
layover airport(s), and layover length(s).

**Step 4 — Rank.** Select the best options prioritising **first number of stops,
second travel time**, honouring the user's stated time constraints. Report the
one-way price of each selected flight.

### Deliberate deviations from the original request

Two aspects of the original specification were changed during design, both
because the data made them unnecessary:

- **Price is not a separate lookup step.** The original step 4 called for
  finding the one-way price of each chosen flight. Price arrives in the same
  response as the search, so it is stored as a column on every row from the
  start. The requirement is met; the extra round trip is not needed.
- **No vector search.** The original suggestion was SQLite with vector search on
  top. Every attribute that ranking depends on — stops, duration, departure and
  arrival time, price — is an exact numeric or temporal filter. Vector search
  would add an extension dependency and an embedding step per row while
  answering nothing SQL cannot. Plain SQLite with indexes is used instead.

---

## 2. Decision records

### D1 — Google Flights direct fetch is the primary data source

Google encodes an entire search into a base64 protobuf `tfs` URL parameter. A
single unauthenticated HTTP request returns a page whose `aria-label` attributes
contain price, stop count, departure and arrival times, total duration, and
every layover airport with its length.

*Rejected:*
- **Amadeus Self-Service** — the developer portal was decommissioned on
  **2026-07-17**. Keys are deactivated and no new ones are issued. The obvious
  free flight API no longer exists.
- **Duffel** — booking-oriented, requires account approval, charges per search
  beyond a search-to-book ratio.
- **Kiwi Tequila** — no self-service tier.
- **Firecrawl / crawl4ai** — the page is server-rendered enough that a direct
  fetch returns the full result set. A scraping service would add recurring cost
  and a dependency while returning no data the direct fetch does not already
  provide.

### D2 — SerpApi is a fallback, never the primary

Active only when `SERPAPI_API_KEY` is set, and only after the primary path fails
to parse any rows. Provides resilience if Google changes markup, without making
the common case cost money. Note it searches one airport pair at a time, so a
multi-airport leg costs one credit per pair — the opposite of D4's economics.

### D3 — Python, with dependencies chosen on merit

Explicitly **not** stdlib-only. A stdlib implementation is possible but worse;
convenience is not a design goal. Each dependency must earn its place:

| Package | Why, versus the obvious alternative |
|---|---|
| `curl_cffi` | Impersonates real Chrome TLS/JA3 fingerprints. `requests`/`urllib` present a trivially detectable TLS signature; this is the single largest factor in not being blocked. |
| `selectolax` | Lexbor-backed CSS selection over 3–4 MB documents. Regex is brittle to markup shifts; `bs4` is far slower at this size. |
| `protobuf` + `grpcio-tools` | A real `.proto` for the `tfs` schema. The schema is the most fragile part of the system and deserves to be declared, not hand-rolled. `grpcio-tools` is dev-only. |
| `pydantic` | Validation between parse and storage. Parsing scraped HTML is precisely where silent field corruption occurs. |
| `tenacity` | Exponential backoff with jitter. |
| `timezonefinder` | Airport lat/lon → timezone, so stored timestamps are unambiguous. |
| `typer` + `rich` | CLI and terminal tables. |

Runtime is `uv`. The CLI is a real package with a console-script entry point, so
it runs correctly from an arbitrary working directory.

### D4 — One request per date per direction, regardless of airport count

The origin and destination fields in the `tfs` protobuf are *repeated*, so an
entire metro area fits in one request. SFO+OAK+SJC → JFK+LGA+EWR is a single
fetch returning ~84 flights across the pair matrix.

Request count scales with **dates**, not with airports. A 3-outbound / 3-return
trip is 6 requests, not 54. This is the primary defence against rate limiting;
impersonation and backoff are secondary.

*Accepted cost:* Google returns the best options across the matrix and may omit
weak pairs, so per-pair coverage is not guaranteed exhaustive. Acceptable —
omitted pairs are by construction the uncompetitive ones.

### D5 — The trip flag is always one-way

`Query.trip = 2`, never 1. At `trip=1` Google quotes round-trip totals for a
single-leg query and every stored price is silently wrong. This was a real bug
during development, caught only because the `aria-label` reads
`round trip total`.

This is treated as a correctness invariant, not a preference — see I1.

### D6 — Storage is contained in the plugin directory

Nothing is written under `~/.claude`. The plugin is self-sufficient: one
directory holds everything it owns.

### D7 — The split is text versus binary, not long-lived versus short-lived

- `data/` — git-tracked, plain text. Schema (`schema.sql`) and curated
  city→airport knowledge (`airports/<city>.md`).
- `var/` — gitignored, derived. The SQLite database and the cached airport
  subset, both rebuildable from the tracked text.

A fresh clone self-initializes: the schema is applied and curated airports are
seeded from markdown on the first command, with no network and no setup.

### D8 — The database is deliberately not committed

Committing it would defeat the retention design in D10:

1. Git stores a binary as a full copy per revision, so a file touched on every
   search accumulates history that pruning can never reclaim — the working file
   shrinks while every prior version stays in `.git` forever.
2. Every search would leave a dirty, unmergeable binary in `git status`.
3. Fare history is a record of where and when the user travels, published on
   push.

Tracking text and deriving the binary avoids all three and loses nothing, since
the markdown holds the only content worth sharing.

*Consequence:* a version bump of an installed plugin (install paths are
version-scoped) restores curated airports from tracked text and discards only
cached fares — which would be stale regardless.

### D9 — Curated markdown is the source of truth; the database is a derived index

Curation writes the markdown first, then upserts the database. A pull request
shows "added SWF to New York" in plain text rather than an opaque binary diff,
and deleting `var/` never loses curation.

Because these files live in the repo rather than Claude Code's own memory
directory, they are not auto-loaded into context; the skill reads them
explicitly. This is intended — recall becomes deterministic and identical from
every project, instead of working only in the project where the city was first
looked up.

### D10 — Retention is automatic and bounded twice

Measured: one full trip search is ~480 rows / ~284 KB. Under 7-day retention
that plateaus at ~1.9 MB for a search per day, ~9.7 MB at five per day.

- Pruning runs at the **start of every search** — no cron job, no command the
  user must remember.
- Two independent bounds, whichever bites first: **age** (7 days, configurable;
  `0` deletes immediately after ranking) and **count** (50 runs), so a burst of
  searches in a single day cannot balloon the file.
- `PRAGMA auto_vacuum = FULL` returns freed pages to the OS. Must be declared
  before the first `CREATE TABLE`; changing it later requires a full `VACUUM`.
- `PRAGMA foreign_keys = ON` plus `ON DELETE CASCADE` means pruning a run takes
  its flights and layovers with it.
- The 12 MB OurAirports download is never persisted in full — only the
  scheduled-service subset is cached.

### D11 — `journal_mode = DELETE`, not WAL

This is a single-process CLI, so WAL buys nothing. It would add `-wal` and
`-shm` sidecar files and defer writes out of the main file, which both grows the
on-disk footprint and makes the database size misleading immediately after a
delete. One file is the guarantee; WAL breaks it.

### D12 — Ranking is stops, then duration — never price first

`ORDER BY stops ASC, duration_min ASC`, with price as a final tiebreak only.
Time constraints are applied as `WHERE` filters on local clock time before
ordering. This is the user's stated priority and is not to be "improved" into a
price-weighted or composite score.

Time-of-day filters compare clock time and ignore the calendar day, so a 06:59
next-day arrival satisfies `--arrive-before 23:00`. Use `--no-red-eye` to
exclude next-day arrivals; the two filters are deliberately orthogonal.

### D13 — Airport viability is an agent judgment call

The OurAirports dataset flags general-aviation fields (Teterboro, Westchester,
San Carlos, Buchanan Field) as having scheduled service. No available data field
separates them cleanly from airports a traveller would actually use, so the
skill instructs the agent to curate and the CLI exposes `--exclude`. Curation is
recorded with a reason and persists.

### D14 — Every row keeps its source text

`raw_label` stores the original `aria-label` so a future parser fix can
re-derive fields without re-fetching. It is roughly two-thirds of per-row
storage and can be disabled with `--no-raw`. Retained by default: re-fetching
costs requests and risks blocking, while disk is cheap and bounded by D10.

### D15 — Test fixtures are stored gzipped

Raw captured pages are 3–4 MB each; gzipped they are ~320 KB. Since git keeps
every byte permanently, the same reasoning as D8 applies. 7.3 MB → 656 KB.

---

## 3. Invariants

Statements that must remain true. Each names the test that enforces it. An
invariant without a test is a gap, and should be visible as one.

This table covers invariants, not the whole suite — 38 of the 48 tests appear
here. The remainder (input validation, `slugify`, URL construction, and similar)
are supporting checks that do not encode a decision.

| # | Invariant | Enforced by |
|---|---|---|
| I1 | The `tfs` trip flag is one-way; round-trip totals are never stored | `test_trip_flag_is_one_way`, `test_round_trip_page_raises`, `test_prices_are_one_way` |
| I2 | The encoder reproduces a known-good `tfs` string byte for byte | `test_reproduces_known_good_string` |
| I3 | Multiple origins and destinations survive a protobuf round trip | `test_multi_airport_round_trips` |
| I4 | One request covers the full airport pair matrix | `test_multi_airport_covers_the_matrix` |
| I5 | Every parsed offer has stops, duration, airline, price, and a valid time ordering | `test_every_offer_has_the_required_fields` |
| I6 | Departures land on the searched date; overnight arrivals roll to the next day | `test_departs_on_the_searched_date`, `test_overnight_flights_roll_to_the_next_day` |
| I7 | Layover count matches stop count and attaches to the correct flight | `test_layovers_attach_to_the_right_flight`, `test_nonstop_flights_have_no_layovers` |
| I8 | An empty page parses to `[]` rather than raising | `test_empty_page_yields_nothing` |
| I9 | Fare-brand duplicates collapse to one row at the lowest price | `test_dedupe_collapses_fare_brands`, `test_dedupe_keeps_the_cheapest` |
| I10 | A clone with no `var/` produces a working database | `test_fresh_database_self_initializes` |
| I11 | Applying the schema twice is safe | `test_connect_is_idempotent` |
| I12 | `auto_vacuum` and `foreign_keys` are on | `test_auto_vacuum_is_enabled`, `test_foreign_keys_are_enforced` |
| I13 | **Pruning returns disk to the OS** — asserted in bytes, not rows | `test_prune_actually_reclaims_disk` |
| I14 | Pruning orphans nothing | `test_no_orphaned_layovers`, `test_prune_cascades_to_flights_and_layovers` |
| I15 | Both retention bounds work independently | `test_prune_by_age_removes_stale_runs`, `test_prune_by_run_count` |
| I16 | Purging fares keeps curated airports | `test_purge_keeps_curated_airports` |
| I17 | Deleting a city's markdown actually forgets the city | `test_seeding_reconciles_deleted_cities` |
| I18 | Curated markdown round-trips without loss, including viability and reason | `test_city_memory_round_trips` |
| I19 | Airport names resolve to the correct IATA despite wording mismatches | `test_wording_mismatch_resolves_to_the_right_airport` |
| I20 | Origin and destination resolve only within the codes actually searched | `test_restricting_to_searched_codes_is_exact` |
| I21 | Layover airports resolve outside curated cities | `test_layover_airports_resolve_outside_curated_cities` |
| I22 | Unknown names resolve to `None` rather than a wrong guess | `test_unknown_name_returns_none` |
| I23 | **Stops outrank duration** — a faster one-stop never beats a slower nonstop | `test_stops_outrank_duration` |
| I24 | Every time constraint filters correctly and narrows to a strict subset | `test_depart_after_filters`, `test_max_stops_filters`, `test_no_red_eye_excludes_next_day_arrivals`, `test_constrained_result_is_a_subset` |
| I25 | Per-date constraints override the wildcard | `test_per_date_constraint_beats_wildcard`, `test_criteria_falls_back_to_wildcard_constraint` |

I13 and I23 are the two most easily broken by a well-meaning change, and the
two whose breakage is least visible. I13 in particular: a delete-only
implementation passes every row-count test and still leaks disk forever.

---

## 4. Data contract

### The `tfs` protobuf

Field numbers are **Google's, not ours**. Renumbering silently produces a query
Google interprets differently. Fields named `unknown_*` are constants observed
in real requests; omitting them changes the response.

```protobuf
message Airport { int32 kind = 1; string code = 2; }   // kind is always 1

message Leg {
  string date = 2;                 // YYYY-MM-DD
  repeated Airport origin = 13;    // repeated -> multi-airport in one request
  repeated Airport dest   = 14;
}

message Query {
  int32 unknown_1 = 1;    // observed: 28
  int32 unknown_2 = 2;    // observed: 2
  repeated Leg legs = 3;
  int32 adults = 8;
  int32 seat = 9;         // 1=economy 2=premium 3=business 4=first
  int32 unknown_14 = 14;  // observed: 1
  int32 trip = 19;        // 1=round-trip 2=ONE-WAY 3=multi-city  -- see D5/I1
}
```

Serialized → `base64.urlsafe_b64encode` → padding stripped → passed as
`?tfs=` to `https://www.google.com/travel/flights`.

Reference value, SFO→JFK one-way on 2026-09-15:

```
CBwQAhoeEgoyMDI2LTA5LTE1agcIARIDU0ZPcgcIARIDSkZLQAFIAXABmAEC
```

### Parsing surface

Flight rows are `li.pIav2d`. All fields come from `aria-label` attributes within
each row, which is the most stable surface available: class names and DOM shape
churn, but the accessibility text is user-facing copy.

Two label shapes are consumed:

```
From 175 US dollars. Nonstop flight with Alaska. Leaves San Francisco
International Airport at 1:41 PM on Tuesday, September 15 and arrives at
John F. Kennedy International Airport at 10:29 PM on Tuesday, September 15.
Total duration 5 hr 48 min.

Layover (1 of 1) is a 3 hr 37 min layover at Hartsfield-Jackson Atlanta
International Airport in Atlanta.
```

Labels carry no year, and Google separates time from AM/PM with a narrow
no-break space (U+202F). Both are handled in normalisation.

### SQLite schema

Defined in `data/schema.sql`. Two pragmas are load-bearing rather than
incidental, and are documented in place:

- `PRAGMA auto_vacuum = FULL` — must precede the first `CREATE TABLE` (D10, I13)
- `PRAGMA foreign_keys = ON` — set per connection; `ON DELETE CASCADE` is inert
  without it (D10, I14)

Tables: `city_airports` (long-term, seeded from markdown), and `runs` /
`flights` / `layovers` (short-term, cascade-deleted together).

---

## 5. Failure modes observed in the wild

Four bugs found during the build. All four fail **silently** — none raises an
error or produces an obviously wrong result — which is why they are recorded
rather than left to be rediscovered.

### F1 — Google soft rate-limits with HTTP 200, not an error status

Two requests fired back-to-back with no delay: the second returned HTTP 200 with
the search form correctly populated and **every result row stripped out**.

*Symptom:* "no flights found" for a route that plainly has flights.
*Why it matters:* retrying only on 5xx/429 would never retry this.
*Handling:* an empty parse is a retryable condition, with jittered delays
between requests and exponential backoff. Confirmed reliable afterwards across
12 requests spanning four airport-matrix shapes.

### F2 — Jaccard name matching selected an airport on the wrong continent

Resolving Google's "San Jose Mineta International Airport" by Jaccard similarity
returned **SJI (San Jose, Philippines)** rather than SJC (California), because
the correct answer's extra words counted against it: `{san, jose}` scores 0.67
against `{san, jose, mineta}` while `{norman, y, mineta, san, jose}` scores 0.60.

*Symptom:* a Bay Area flight silently attributed to a Philippine airport.
*Handling:* score by coverage of the *query's* distinctive tokens, with extra
words only as a tiebreak; and restrict origin/destination resolution to the
codes actually searched, which makes those exact rather than inferred.

### F3 — A derived index outlived its source

Seeding only inserted, never reconciled. Deleting a city's markdown left the
database still serving that city, so the declared source of truth was not
actually authoritative.

*Symptom:* a "forgotten" city keeps returning results.
*Handling:* seeding reconciles — rows whose markdown no longer exists are
dropped. Also, an explicit curation request re-curates rather than replaying the
cache, so `--exclude` is never silently ignored.

### F4 — WAL mode concealed the on-disk footprint

With `journal_mode = WAL`, writes sit in a sidecar file and the main database
reports a stale size, so a disk-reclaim check appeared to pass on an empty file.

*Symptom:* retention looks correct while the footprint is elsewhere.
*Handling:* `journal_mode = DELETE` (D11), and the reclaim test asserts on bytes.

---

## 6. Non-goals and limitations

- **Personal trip planning only.** Request volume stays low. No caching for
  redistribution, no hosted service, no bulk fare harvesting.
- **Parsing depends on Google's markup.** `aria-label` text is more stable than
  class names but is not a contract. The fixture tests fail loudly rather than
  returning zero silently.
- **Per-pair coverage is not exhaustive** — see D4.
- **No booking.** The plugin finds and ranks flights; it does not purchase them
  or hold fares. Prices are point-in-time and go stale, which is why retention
  is 7 days.
- **Not a fare tracker.** There is no price-history or alerting design; the
  short-term tables are a working set, not a time series.

---

## 7. Change protocol

What to re-verify when a given thing changes.

| If you change | Re-verify |
|---|---|
| `tfs.py` or `flights.proto` | I2 (byte-for-byte reference string) and I1. Regenerate bindings: `uv run python -m grpc_tools.protoc -I src/flight_finder/proto --python_out=src/flight_finder/proto src/flight_finder/proto/flights.proto` |
| Parser regexes in `parse.py` | Run the fixture tests; if Google's markup moved, re-capture fixtures, re-gzip them (D15), and confirm row counts in I4 and `test_extracts_every_row` |
| `data/schema.sql` | That `auto_vacuum` still precedes the first `CREATE TABLE` (I12, I13), that every DDL statement stays `IF NOT EXISTS` (I11), and that cascades survive (I14) |
| Retention logic | I13 in particular — assert bytes, never rows |
| Ranking in `rank.py` | I23. Price must not enter the ordering above duration |
| Airport resolution | I19–I22, especially the SJC/SJI case |
| Anything touching `var/` paths | That `git status` stays clean after a search, and that `rm -rf var/` still fully recovers |

Adding a new invariant should mean adding a row to §3 and a test in the same
change.
