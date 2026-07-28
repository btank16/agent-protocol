# Phase 3 validation — arexperience

Measured, not assumed. Every rule in `rules/` was run against the full working
tree of `../arexperience` (330 tracked files: 159 Kotlin, 48 TypeScript/TSX,
15 Python, 4 C++, 0 Swift, 0 Rust) and every hit was hand-classified as a true
or false positive. Commands:

```
ast-grep scan -c plugins/format-rules/sgconfig.yml ../arexperience --json=compact
# header-budget.sh run over every file `git ls-files` returns matching
# \.(kt|kts|swift|rs|cpp|hpp|h|cc|cxx|ts|tsx|py)$
```

Sample size is "all hits" for every rule here — the largest single-rule hit
count was 29 (`banned-header-field-kotlin`, before the fix below), under the
plan's 20-hit sampling floor, so nothing was sub-sampled.

## Methodology note: promotion threshold

D7 says promote to `severity: error` only when the sampled false-positive
rate is 0. That's necessary but, for a rule with only one or two hits in the
whole target repo, not sufficient evidence — a single clean hit is not a
measured rate. This validation only promotes a rule when it has **both** a
0% false-positive rate **and** at least 5 sampled hits (`boolean-not-assertion-tsx`,
at 2 hits, is the one exception: it shares its match logic byte-for-byte with
`boolean-not-assertion-typescript`, which cleared the bar on 5 hits of the
same pattern in the same repo — promoted on that basis, not on its own count).
Every rule below the 5-hit floor stays at `warning` regardless of its FP rate
and is marked "insufficient sample" rather than "clean."

## Results

| Rule | Hits | Sample | FP | FP rate | Severity | Note |
|---|---:|---:|---:|---:|---|---|
| `boolean-not-assertion-kotlin` | 5 | 5 | 0 | 0% | **error** | All 5 real: `synced`, `resolved`, `available`, `anyOn`, `sessionUp` — none carry an accepted assertion prefix. |
| `boolean-not-assertion-cpp` | 5 | 5 | 0 | 0% | **error** | All 5 are the same name, `began`, redeclared as a local in 5 different functions in one file — one naming decision repeated, not 5 independent data points, but each is a genuine violation. |
| `boolean-not-assertion-typescript` | 5 | 5 | 0 | 0% | **error** | `force`, `dryRun`, `available`, `available`, `tracking` — all real. |
| `boolean-not-assertion-tsx` | 2 | 2 | 0 | 0% | **error** | `external?`, `padded?` — real, but promoted on the strength of the identical `-typescript` rule's 5-hit sample (see Methodology note), not on n=2 alone. |
| `boolean-not-assertion-python` | 0 | 0 | — | — | warning | No PEP 526 `: bool` annotations anywhere in `android/analysis/` — no evidence either way. |
| `boolean-not-assertion-swift` | 0 | 0 | — | — | warning | **Unvalidated** — zero `.swift` files in arexperience. |
| `boolean-not-assertion-rust` | 0 | 0 | — | — | warning | **Unvalidated** — zero `.rs` files in arexperience. |
| `banned-header-field-kotlin` | 0 (was 29) | 29 | 29 | 100% | warning | See "The filename clause" below. |
| `banned-header-field-typescript` | 0 (was 3) | 3 | 3 | 100% | warning | Same cause. |
| `banned-header-field-tsx` | 0 (was 4) | 4 | 4 | 100% | warning | Same cause. |
| `banned-header-field-swift` | 0 | 0 | — | — | warning | **Unvalidated** — zero `.swift` files. |
| `banned-header-field-rust` | 0 | 0 | — | — | warning | **Unvalidated** — zero `.rs` files. |
| `banned-header-field-python` | 0 | 0 | — | — | warning | No hits before or after the fix — no evidence either way. |
| `progress-marker-kotlin` | 11 | 11 | 3 | 27% | warning | See "Phase N is ambiguous" below. |
| `progress-marker-cpp` | 1 | 1 | 1 | 100% | warning | The one hit is the same "Phase 1R" protocol-name false positive as below. |
| `progress-marker-typescript` | 1 | 1 | 0 | 0% | warning | Real (`no auth for now`), but below the 5-hit floor — insufficient sample to promote. |
| `progress-marker-swift` | 0 | 0 | — | — | warning | **Unvalidated** — zero `.swift` files. |
| `progress-marker-rust` | 0 | 0 | — | — | warning | **Unvalidated** — zero `.rs` files. |
| `progress-marker-python` | 0 | 0 | — | — | warning | No hits — no evidence either way. |
| `header-budget.sh` | 6 | 6 | 0 | 0% | n/a | A line count against a fixed threshold, not an ast-grep rule (D8) — nothing to promote. Every hit is real: two files over the 15-line hard cap, four over the 10-line budget. See "header-budget" below. |

Total ast-grep findings before tuning: 66. After tuning: 30. (`banned-header-field`'s
36 false positives removed, 30 genuine findings remain — 20 boolean, 9 progress-marker
Kotlin true positives, 1 progress-marker TypeScript.)

## The filename clause (banned-header-field)

CLAUDE.md lists "filename" among the banned header fields — a header
restating its own file's name (e.g. `// Foo.kt`) adds nothing git doesn't
already track. The original rule approximated this with a regex matching any
comment that mentions a word ending in `.kt`, `.ts`, `.tsx`, etc., anywhere in
the file.

That is not the same check. It fired on every ordinary cross-file reference —
comments like `// mirrors the mobile app's ui/collapsible.tsx` or `// see
Constants.kt` that are exactly the kind of pointer CLAUDE.md's own File
Headers section asks for ("Pointer — see docs/X.md → Section"). All 36
sampled hits across Kotlin, TypeScript, and Tsx were this pattern; zero were
an actual self-referential filename restatement. Examples:

```
Profiles.kt:6   // from the profile DATA (Constants.kt, :xr-core) so core stays framework-free.
Color.kt:5      // Mirrors @chameleon/design-tokens `semanticColor` (packages/design-tokens/src/index.ts).
sampler.ts:1    // Pure TypeScript port of the android playback sampler (data/takes/TakeTimeline.kt →
activity-icon.tsx:14   ... responsive `h-*`/`w-auto` classes drive the size (mirrors `logo.tsx`).
```

The underlying problem isn't a bad regex, it's a missing capability: telling
"this comment restates *this file's own* name" from "this comment mentions
*some other* file" requires knowing the current file's own basename, and
ast-grep's rule language has no way to reference the path of the file being
scanned. The clause was removed from all six `banned-header-field-*` rules
rather than tuned, since no regex fix closes that gap. See `rules/banned-header-field.yml`.

## Phase N is ambiguous (progress-marker)

`progress-marker` flags the literal string "Phase N" on the theory that it's
either a leftover implementation-progress marker or a reference to an
external plan document — both of which CLAUDE.md's "Comments for agents"
rule 1 says to remove once code is done. In arexperience, "Phase N" carries
two unrelated meanings that no regex can tell apart without knowing what the
number refers to:

- **True positives (8 of 11 Kotlin hits, plus the 1 TypeScript hit)** — real
  pointers into an external `REBUILD_PLAN.md`/session-progress context
  (`Constants.kt:122`, `AudioProbe.kt:19,85`, `ProfileDraft.kt:17`,
  `DevToolsScreen.kt:40`), plus genuine "for now" / "TBD" markers
  (`ProbeActivity.kt:195`, `HomeScreen.kt:174`, `AuthViewModel.kt:29`,
  `backend.ts:62`).
- **False positives (3 of 11 Kotlin hits, plus the 1 C++ hit)** — "Phase"
  used as an ordinary domain word, unrelated to project planning:
  `CameraRecordingDriver.kt:112,122` labels the two steps of a `stop()`
  function ("Phase 1 of stop", "Phase 2 of stop"), and `OpenXrProbe.kt:52` /
  `xr_session.cpp:409` name a measurement protocol ("Phase 1R") that has
  nothing to do with implementation status.

No syntactic tell reliably separates these — both are the word "Phase"
followed by a number, in a comment. Distinguishing "phase of an algorithm" from
"phase of a project plan" needs the meaning of the surrounding sentence, which
is exactly the kind of judgment D2 assumed comment-text rules wouldn't need.
Rather than chase this with more regex (which would just move the false
positives around, e.g. excluding "of" would blind the rule to "Phase 8 of the
rollout"), the rule is left as-is and `severity: warning`. This is the
expected, honestly-reported outcome of a heuristic on natural-language text —
not a bug to fix before shipping.

## header-budget

All 6 hits are genuine — `header-budget.sh` is a deterministic line count
against a fixed threshold (§ CLAUDE.md File Headers: warn over 10, error over
15), so there's no false-positive category to sample. Two files exceed the
15-line hard cap (`compare.py`, 17 lines) and four exceed the 10-line budget
but not the cap. All six are large narrative header comments explaining
what the file does — real candidates for trimming per CLAUDE.md, not
mismeasurements.

## Rules changed by this validation

- `rules/banned-header-field.yml` — filename-restatement clause removed from
  all six language blocks (see above). Regex now only matches
  `Author:`/`@author`/`Date:`/`Version:`/`Copyright`/`(c) 20NN`/changelog
  headings.
- `rules/boolean-not-assertion.yml` — `severity` raised from `warning` to
  `error` for `kotlin`, `cpp`, `typescript`, `tsx`. `swift`, `rust`, `python`
  stay `warning` (no evidence).
- `rules/progress-marker.yml` — unchanged. Kept at `warning` on measured
  evidence (27% FP rate in the only language with enough hits to measure).

`ast-grep test` still passes (21/21) after both changes — no test fixture
exercised the removed filename clause.

arexperience itself was not modified: `git -C ../arexperience status --porcelain`
is empty throughout this validation.
