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

## Setting up a repo's commit gate

`/format-rules-init` vendors `sgconfig.yml` + `rules/` into `<repo>/.format-rules/`
(committed, diffable, so CI and every contributor's authoring hook run the
same rules — D4 in `PLAN.md`), then writes a stock-linter config for each
language the repo actually has, then `lefthook.yml`. Each stock config
enables only what ast-grep can't check without type or scope information
(D1) and explicitly disables the one rule that would otherwise double-report
what an ast-grep rule already owns (D2):

| Language | Config | Enables | Disables |
|---|---|---|---|
| Kotlin | `.format-rules/detekt.yml`, wired into `build.gradle.kts` | `BooleanPropertyNaming`, `VariableMinLength`, `FunctionMinLength` | `ForbiddenComment` |
| TypeScript | `.format-rules/eslint.format-rules.mjs`, spread into the repo's flat ESLint config | `@typescript-eslint/naming-convention` (needs `projectService`), `id-length`, `unicorn/prevent-abbreviations` | `no-warning-comments` |
| Python | `ruff.toml`, one per Python project without its own | ruff `N`, `ERA001`, `D` | `FIX`, `TD` |
| C++ | `.clang-tidy` | `readability-identifier-naming`, `readability-identifier-length` | — |
| Swift | `.swiftlint.yml` | `identifier_name` | `todo` |
| Rust | `clippy.toml` | `min_ident_chars` threshold (the lint itself is allow-by-default; the crate still needs `#![warn(clippy::min_ident_chars)]`) | — |

Every short-name threshold above is the same number: CLAUDE.md's Naming rule
5 caps plain identifiers at **3 characters**, so each config requires **4**.

C++, Swift and Rust get no boolean-prefix check from their stock linter —
none of clang-tidy, SwiftLint or clippy has anything like detekt's
`BooleanPropertyNaming` or typed ESLint's `naming-convention`, so those three
languages rely on the ast-grep rule's partial, untyped-declaration-only
coverage (D9) with nothing filling the gap it leaves.

`lefthook.yml` runs formatters (best-effort — a missing formatter binary is
skipped, same as the authoring hook) and then ast-grep, ruff and typos
against staged files; those three are the actual gate and are not skipped
around, so a commit is blocked on a real finding. `lefthook install` still
needs to be run once per clone to activate it — init only writes the config.

`/format-rules-update` re-syncs `.format-rules/sgconfig.yml` and
`.format-rules/rules/` from the plugin's current copy, showing the diff
before writing and writing nothing when there isn't one. It does not touch
the stock-linter templates, `lefthook.yml`, or the CI workflow — re-run
`/format-rules-init` for those.

## Setting up a repo's PR gate

`/format-rules-init` also writes `.github/workflows/format-rules.yml` —
creating `.github/workflows/` if the repo doesn't have one yet. It runs
ast-grep against the whole repository plus whichever of detekt, typed
ESLint, ruff, clang-tidy, SwiftLint and clippy apply to the languages
present, and reports every finding through two channels that, unlike a PR
review comment, aren't restricted to lines inside the diff:

- The ast-grep findings, as SARIF, uploaded to GitHub code scanning
  (`github/codeql-action/upload-sarif`) — the complete, browsable backlog,
  since GitHub truncates how many Checks annotations a run can show.
- Every tool's findings as `github-pr-check` annotations via reviewdog, for
  a convenience view without leaving the PR.

**Nothing here blocks a merge, and nothing here fixes anything.** Every
reviewdog call runs `-filter-mode=nofilter -fail-level=none`, every linter
step ends `|| true`, and no agent should treat a CI finding as something to
go fix — this plugin is prevention for new code, not remediation of the
backlog it surfaces. That's a separate decision, made with the counts this
job produces, using `readability-remediation`.

Two gaps, both surfaced rather than hidden:

- **clang-tidy needs `compile_commands.json`.** It's deferred at the commit
  gate as disproportionate for a handful of files, and in CI it quietly
  does nothing and says so in the job summary until the target repo has one
  — see `.clang-tidy` in the table above for what it checks once it does.
- **SwiftLint and clippy ship unvalidated**, same as their ast-grep rules —
  no CI run has ever exercised either step against real findings.

## Commands

| Command | What it does |
|---|---|
| `/format-rules-doctor` | Which enforcement tools are installed, and what to install for the rest |
| `/format-rules-init` | Vendor the ast-grep rules and set up a repo's commit and PR gates |
| `/format-rules-update` | Re-sync a repo's vendored ast-grep rules from the plugin |

## Install

Add this plugin from the marketplace, then run `/format-rules-doctor` to see
what's already on your machine. No tool listed there is required to start
using format-rules — every gate degrades silently around whatever is
missing, and doctor is where that gets reported.
