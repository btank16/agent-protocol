---
description: Find the best flights for a trip, ranked by fewest stops then shortest travel time
argument-hint: [trip description, e.g. "SF to New York Sep 15-16, back Sep 22, land before 6pm"]
---

Find flights for this trip: $ARGUMENTS

Follow the `flight-search` skill. In short:

1. **Collect criteria.** Outbound date(s), return date(s), departure city,
   destination city, and any time constraints per travel day. Resolve relative
   dates to `YYYY-MM-DD` and confirm them. Ask for anything missing rather than
   guessing — but if the user clearly gave everything, proceed without a
   round trip of questions.

2. **Resolve airports** for both cities with
   `cd "${CLAUDE_PLUGIN_ROOT}" && uv run flight-finder airports "<city>"`.
   Curate the result yourself: drop general-aviation fields with no meaningful
   scheduled service via `--exclude`. Cities already curated are remembered —
   say so when reusing one.

3. **Search** with `uv run flight-finder search --from ... --to ... --out ... --ret ...`.
   Each date is searched one-way in both directions, and every result is stored.

4. **Rank and report** with `uv run flight-finder rank <run_id>`, applying the
   user's time constraints via `--depart-after` / `--arrive-before` /
   `--max-stops` / `--no-red-eye`, or `--constraints` for per-day rules.

Present the best options for each date in each direction with the one-way price,
stops, layover airports and durations, and total travel time. Flag red-eyes and
next-day arrivals. If constraints eliminated every option for a date, say so
explicitly instead of returning an empty table.
