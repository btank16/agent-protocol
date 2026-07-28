# format-rules

Enforces the naming and comment rules in [`CLAUDE.md`](../../CLAUDE.md) with
tooling instead of an agent remembering them across a shrinking context
window. Prevention, not cleanup — it never touches a repo's existing backlog,
in any gate, at any phase.

## The three gates

| Gate | When | What runs |
|---|---|---|
| Authoring | Every `Write`/`Edit` | A `PostToolUse` hook scans the file with ast-grep and a header-length check, and hands findings back to the agent as stderr so it fixes them before you see them |
| Commit | `git commit` | lefthook runs formatters and the fast, single-binary linters (ast-grep, ruff, typos) on staged files |
| PR | CI | The linters that need project context — detekt, typed ESLint, clippy, clang-tidy — run over the whole repository and post findings via reviewdog and a SARIF upload |

The PR gate reports the entire backlog, not just the diff, and fails nothing.
Whether that backlog is ever remediated is a separate decision — the tool for
it is `readability-remediation`, not this plugin.

## The ast-grep rules

Three rules, each with its own test in `tests/rules/` (`ast-grep test`),
covering Kotlin, Swift, Rust, C++, TypeScript, Tsx, and Python — one
`ast-grep` rule block per language. Every rule shipped at `severity: warning`
until Phase 3 measured its false-positive rate against
[`arexperience`](../../PLAN.md); see [`VALIDATION.md`](VALIDATION.md) for the
per-rule counts. `boolean-not-assertion-{kotlin,cpp,typescript,tsx}` measured
a 0% false-positive rate and are now `severity: error`. Every other rule —
including `boolean-not-assertion-{swift,rust,python}` and all of
`banned-header-field` and `progress-marker` — stays `warning`, either because
sampling found real false positives or because there wasn't enough evidence
(too few hits, or no matching files) to promote it.

**Swift and Rust rules ship unvalidated.** `arexperience` has zero Swift and
zero Rust files, so those language blocks were never exercised against real
code — their only coverage is the Phase 1 fixtures in `tests/rules/`.

| Rule | Catches |
|---|---|
| `boolean-not-assertion` | A type-annotated boolean declaration whose name isn't an assertion |
| `banned-header-field` | `Author:`, `@author`, `Date:`, `Version:`, `Copyright`, or a changelog heading in a comment |
| `progress-marker` | `Phase N`, `Step N`, `WIP`, `TODO`, `FIXME`, `TBD`, `for now` in a comment |

`banned-header-field` does **not** check for a comment restating its own
file's name, even though CLAUDE.md lists "filename" among the banned header
fields. Phase 3 found that the naive version of that check — matching any
comment that mentions a filename with a known extension — fired on ordinary
cross-file references (`// mirrors ui/collapsible.tsx`, `// see Constants.kt`)
throughout the file, not just in headers: every one of 36 sampled hits was a
false positive. ast-grep has no way to compare a comment's text against the
*current* file's own name to tell the two apart, so the check was dropped
rather than shipped broken. See `VALIDATION.md` for the sample.

`boolean-not-assertion` only sees **type-annotated** declarations (`val ready:
Boolean`, `let ready: Bool`, `bool ready`, `ready: bool`, …) — ast-grep has no
type checker, so an untyped `val ready = compute()` is invisible to it. That
gap is closed per-language in Phase 4 by detekt (`BooleanPropertyNaming`) and
typed ESLint (`naming-convention`); everywhere else it's a known, documented
hole (see D9 in `PLAN.md`).

A name passes if it starts with `is`, `has`, `are`, `can`, `should`, `did`,
`will`, or `was` (camelCase languages) / `is_`, `has_`, `are_`, `can_`,
`should_`, `did_`, `will_`, `was_` (snake_case languages), **or** ends in one
of a fixed list of past-participle verbs: `Started`, `Stopped`, `Enabled`,
`Disabled`, `Completed`, `Finished`, `Loaded`, `Muted`, `Locked`, `Paused`,
`Closed`, `Opened` (the CLAUDE.md example is `muxerStarted`). Regex can't do
part-of-speech tagging, so this is a closed list, not a general "past tense"
detector — a boolean named e.g. `processed` on its own (no leading noun) or
`inflight` won't be recognized and will need a comment or an accepted prefix
instead.

**Rule IDs are per-language** (`boolean-not-assertion-kotlin`,
`boolean-not-assertion-swift`, …), not shared across a rule's language blocks.
ast-grep 0.45 rejects a duplicate `id` across rule configs even when the
`language:` differs, and per-language IDs are also what let a `tests/rules/`
YAML file's `id:` unambiguously select which language to parse its inline
code snippets as.

## Commands

| Command | What it does |
|---|---|
| `/format-rules-doctor` | Which enforcement tools are installed, and what to install for the rest |

## Install

Add this plugin from the marketplace, then run `/format-rules-doctor` to see
what's already on your machine. No tool listed there is required to start
using format-rules — every gate degrades silently around whatever is
missing, and doctor is where that gets reported.
