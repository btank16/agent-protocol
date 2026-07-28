# format-rules — spec

Design decisions, verified technical facts, and non-goals for this plugin. This is a
reference for anyone extending it, not a build log — for how the plugin came to exist,
see git history; for usage, see [`README.md`](README.md); for measured false-positive
rates, see [`VALIDATION.md`](VALIDATION.md).

## 1. What this is and why

[`CLAUDE.md`](../../CLAUDE.md) states naming and comment rules for this user's code. Left
to agent memory alone, they decay as context fills — `format-rules` moves enforcement off
memory and onto tooling instead, at the earliest gate that can decide each rule:

1. **Authoring gate** — a `PostToolUse` hook runs a fast scan on every file the agent
   writes and feeds findings back as stderr, so the agent fixes them before you see them.
2. **Commit gate** — lefthook runs formatters and fast linters on staged files.
3. **PR gate** — CI runs the linters that need project context and reports findings via
   reviewdog and a SARIF upload.

This is **prevention**, not cleanup. Fixing the existing backlog is explicitly out of
scope (§7).

## 2. Repository context

**`/Users/blaketanski/code/github/agent-protocol`** — a Claude Code plugin marketplace.

```
.claude-plugin/marketplace.json    registry; every plugin needs an entry
CLAUDE.md                          the rules being enforced (§4)
plugins/flight-finder/             existing plugin — unrelated
plugins/readability-remediation/   existing plugin — see §3
plugins/format-rules/              this plugin
```

`format-rules/`'s own layout:

```
plugins/format-rules/
  .claude-plugin/plugin.json   name, version, hooks/commands registration
  README.md                    usage, the three gates, commands
  SPEC.md                      this file
  VALIDATION.md                Phase 3's measured false-positive rates
  sgconfig.yml                 ast-grep config: ruleDirs, testConfigs
  rules/                       the three ast-grep rules, one YAML per rule
  tests/rules/                 ast-grep test fixtures, one per rule per language
  tests/scripts/               header-budget.sh fixtures
  scripts/                     doctor.sh, header-budget.sh, scan-file.sh, init.sh,
                                _init_edit.py, update.sh
  hooks/hooks.json             PostToolUse wiring for the authoring gate
  templates/                   stock-linter configs, lefthook.yml, and the CI workflow —
                                vendored into a target repo by init.sh
  commands/                    format-rules-doctor.md, format-rules-init.md,
                                format-rules-update.md
```

**`/Users/blaketanski/code/github/arexperience`** — "Chameleon", the polyglot repo used to
validate the rules in Phase 3 and to exercise `init.sh` (always against a scratch copy,
never its working tree). Composition at validation time (330 tracked files):

| Language | Files | Location |
|---|---|---|
| Kotlin | 159 | `android/` — native Compose Galaxy XR app, standalone Gradle |
| TypeScript/TSX | 48 | `web/` — Next.js 16, App Router; npm workspace |
| Python | 15 | `android/analysis/` — has `requirements.txt`, no `pyproject.toml` |
| Kotlin script | 6 | Gradle build files |
| C++ | 4 | `android/xr-openxr/src/main/cpp/` |
| Swift | 0 | — |
| Rust | 0 | — |

Zero Swift and zero Rust files is why those language blocks ship unvalidated (D9, D12,
`VALIDATION.md`). At validation time, arexperience had no detekt, ktlint, ruff config,
clang-tidy, `.editorconfig`, lefthook/pre-commit, or `.github/workflows` directory — every
one of those is something `init.sh` adds, not something it found.

## 3. Relationship to `readability-remediation`

Do not modify, delete, or refactor `plugins/readability-remediation`. It is a *remediation*
tool (finds existing problems, applies renames through each language's refactoring engine,
locks cross-language contracts like JNI symbols and wire keys). `format-rules` is a
*prevention* tool. They coexist. If a change here seems to require changing it, stop and
ask.

## 4. The rules being enforced

The full rules live in [`CLAUDE.md`](../../CLAUDE.md) — read them there rather than a copy
here, so there's one place to keep current. What this plugin actually operationalizes, as
concrete numbers and lists:

| Parameter | Value | CLAUDE.md source |
|---|---|---|
| Short-identifier floor | 4 characters (rule caps plain identifiers at ≤3) | Naming rule 5 |
| Accepted boolean prefixes | `is`, `has`, `are`, `can`, `should`, `did`, `will`, `was` | Naming rule 2 |
| Accepted boolean past-participle suffixes | `Started`, `Stopped`, `Enabled`, `Disabled`, `Completed`, `Finished`, `Loaded`, `Muted`, `Locked`, `Paused`, `Closed`, `Opened` | Naming rule 2 (D11) |
| File header budget | warn over 10 lines, error over 15 lines | File Headers |
| Banned comment markers | `Phase N`, `Step N`, `WIP`, `TODO`, `FIXME`, `TBD`, `for now` | Comments for Agents rule 1 |
| Banned header fields | `Author:`, `@author`, `Date:`, `Version:`, `Copyright`, `(c) 20NN`, changelog headings | File Headers |

## 5. Design decisions

**D1. Stock linters own anything needing type, scope or symbol knowledge. ast-grep owns
comment-text policy and the gaps.** ast-grep is syntax-only: no type checker, no scope
chain, no symbol table. Short-name limits therefore stay with `id-length` /
`VariableMinLength` / `readability-identifier-length` / `min_ident_chars`, which know scope.

**D2. The deliberate exception is comment text.** Progress markers and banned header fields
have stock equivalents in 5 of 6 languages, but that means five pattern lists to keep in
sync, and this policy is idiosyncratic (`Phase N`, `for now`). Comment text needs no
semantic information, so ast-grep is strictly as capable and the pattern list lives once.
**Where ast-grep owns a rule, disable the stock equivalent** so nothing double-reports.

**D3. Never use ast-grep to rename.** `--rewrite` on an identifier fixes the declaration and
leaves every reference broken. Renames belong to `readability-remediation`.

**D4. The init command vendors rules into the target repo.** `${CLAUDE_PLUGIN_ROOT}` changes
on every plugin update and is documented as ephemeral, and CI runs without Claude Code
installed. So init **copies** `sgconfig.yml` + `rules/` into `<target-repo>/.format-rules/`,
committed and diffable. The hook prefers `<repo>/.format-rules/sgconfig.yml` when present and
falls back to the plugin's bundled copy otherwise — so the plugin works in any repo
immediately and becomes authoritative-per-repo after init.

**D5. Gate assignment is decided by run cost, not rule importance.** `ast-grep scan`, `ruff`
and `typos` are single-binary, no project context, milliseconds — they run on every `Edit`.
`detekt` (Gradle daemon), `clang-tidy` (`compile_commands.json`), typed ESLint
(`projectService`) and `clippy` (crate build) cannot, and are not asked to.

**D6. Report everything. Block nothing. Fix nothing.** CI scans the whole repository with
`-filter-mode=nofilter` — the existing backlog is surfaced, not hidden behind a diff filter.
Of 15 annotated Kotlin booleans sampled in arexperience, 10 violate the boolean rule, so the
full backlog across all rules and languages is expected to be in the hundreds. That total is
the point: seeing its real size is what informs whether it is ever worth remediating.
Nothing fails the build (`-fail-level=none`) and **no agent may fix any of it** (§7).

This has a mechanical consequence that must be respected. `github-pr-review` posts inline
review comments, and the GitHub review API can only attach a comment to a line inside the
PR diff — so under `nofilter` every backlog finding would be silently dropped, producing the
exact opposite of the intent. Therefore the full report goes to two places that have no such
restriction:

- **SARIF uploaded to GitHub code scanning** (`github/codeql-action/upload-sarif`) — the
  complete, browsable backlog in the Security tab.
- **A job summary** (`$GITHUB_STEP_SUMMARY`) with per-rule counts, readable without leaving
  the run.

reviewdog stays for the PR-diff view using `-reporter=github-pr-check`, whose Checks-API
annotations can land on any line in any file. Note that GitHub truncates annotations per
check run, so the Checks view is a convenience and **SARIF is the authoritative full report**.

**D7. Every rule starts at `warning` severity.** Promotion to `error` happens per rule, only
after measuring its false-positive rate on real code. Reversing that order teaches people to
bypass the linter.

`VALIDATION.md` (Phase 3) found a 0% false-positive rate necessary but not sufficient: a
rule with only one or two hits in the whole target repo doesn't have a *measured* rate, just
a lucky sample. Promotion requires **both** a 0% false-positive rate **and** at least 5
sampled hits, with one documented exception (`boolean-not-assertion-tsx`, promoted at 2 hits
because it shares its match logic byte-for-byte with `boolean-not-assertion-typescript`,
which cleared the bar independently). A rule below the 5-hit floor stays `warning` regardless
of its false-positive rate — "insufficient sample," not "clean." See `VALIDATION.md` for the
full table.

**D8. `header-over-budget` is a script, not an ast-grep rule.** A run of consecutive `//`
lines is N sibling AST nodes in most grammars, not one node, so ast-grep cannot measure the
comment block a reader actually meets.

**D9. `boolean-not-assertion` in ast-grep matches annotated declarations only.**
`val ready: Boolean` is caught; `val ready = compute()` is not — no type information.
Complete coverage exists only in Kotlin (detekt `BooleanPropertyNaming`) and TypeScript
(`@typescript-eslint/naming-convention` with `types: ["boolean"]`), and init enables both
there. The ast-grep rule is what the other four languages get instead of nothing. Do not
claim this rule is complete.

**D10. `typos` over `cspell`.** Corrections-based rather than dictionary-based, so it needs
almost no allowlist curation. `cspell` would catch more but carries an ongoing curation
tax. Not in v1.

**D11. A boolean name passes by accepted prefix, or by a closed suffix list — not by general
tense detection.** ast-grep's regex has no part-of-speech tagging, so "is this name an
assertion" can't be answered in general. It passes if it starts with `is`, `has`, `are`,
`can`, `should`, `did`, `will`, or `was` (camelCase languages) / the same set with a trailing
underscore (snake_case languages), **or** ends in one of a fixed list of past-participle
verbs: `Started`, `Stopped`, `Enabled`, `Disabled`, `Completed`, `Finished`, `Loaded`,
`Muted`, `Locked`, `Paused`, `Closed`, `Opened` (the CLAUDE.md example is `muxerStarted`). A
boolean named e.g. `processed` on its own, with no leading noun, or `inflight`, won't be
recognized and needs a comment or an accepted prefix instead.

**D12. `banned-header-field` does not check for a comment restating its own file's name**,
even though CLAUDE.md lists "filename" among the banned header fields. The naive version of
that check — matching any comment that mentions a filename with a known extension — fired on
ordinary cross-file references (`// mirrors ui/collapsible.tsx`, `// see Constants.kt`)
throughout the file, not just in headers: every one of 36 hits sampled in Phase 3 was a false
positive. ast-grep has no way to compare a comment's text against the *current* file's own
name to tell the two apart, so the check was dropped rather than shipped broken. See
`VALIDATION.md` for the sample.

**D13. Rule IDs are per-language** (`boolean-not-assertion-kotlin`,
`boolean-not-assertion-swift`, …), not shared across a rule's language blocks. ast-grep 0.45
rejects a duplicate `id` across rule configs even when the `language:` differs, and
per-language IDs are also what let a `tests/rules/` YAML file's `id:` unambiguously select
which language to parse its inline code snippets as.

**D14. The SARIF/code-scanning upload is ast-grep-only.** The stock linters (detekt, typed
ESLint, ruff, clang-tidy, SwiftLint, clippy) report through reviewdog's
`-reporter=github-pr-check` alone, with no SARIF step. That reporter's Checks-API
annotations already aren't diff-restricted the way the Review API is (D6), so nothing needs
the SARIF/codeql-action path to escape the diff-only limitation the way the ast-grep report
does. ast-grep's rules are also the one thing this plugin owns and vendors itself (D4) — the
"complete, browsable backlog in the Security tab" is specifically the vendored ruleset's
report.

**D15. The CI workflow is one static template, not something init customizes per repo.**
Unlike the stock-linter configs (which init writes only for languages present, wired into
each repo's actual build files), `format-rules.workflow.yml` is copied byte-for-byte into
every target repo. Each language's steps guard themselves with a `hashFiles(...)` condition
and locate the relevant project file (`gradlew`, `eslint.config.mjs`, `Cargo.toml`,
`compile_commands.json`) at runtime via `find`, rather than being told where it lives at
init time. A repo with no Rust or Swift files runs those steps' conditions to `false` and
pays nothing.

## 6. Verified technical facts

These were confirmed against current documentation or direct testing. Do not re-research;
do not assume otherwise without evidence.

**ast-grep**
- The CLI binary is named `ast-grep`. **Do not use the `sg` alias** — it's deprecated,
  collides with the pre-existing Linux `sg` (run-as-different-group) command, and prints a
  one-time deprecation warning to stderr on every invocation, which breaks `scan-file.sh`'s
  contract of staying silent on a clean file.
- Supports all six target languages: Kotlin, Swift, Rust, Cpp, TypeScript/Tsx, Python.
- `sgconfig.yml` keys: `ruleDirs` (required), `testConfigs`, `utilDirs`, `languageGlobs`,
  `customLanguages`. **All `ruleDirs` paths resolve relative to the `sgconfig.yml` location.**
- `ast-grep scan -c <path/to/sgconfig.yml>` accepts a config outside the scanned directory.
  `-c` and `-r` (single rule file) are mutually exclusive.
- Exit code **1 if any rule matches at `error` severity**, otherwise 0.
- Output: `--json[=pretty|stream|compact]`, `--format github`, `--format sarif`.
- `--filter <REGEX>` runs only rules whose id matches; `--error=<ID>` / `--warning=<ID>`
  override severity at the command line.
- **ast-grep's `regex:` is the Rust `regex` crate — no lookahead, no lookbehind.** Every
  "name must NOT start with X" rule must be inverted with a `not:` clause.
- One YAML file may hold multiple rules separated by `---`.
- `testConfigs` in `sgconfig.yml` enables `ast-grep test` for rule unit tests. Use it.

**Claude Code plugins**
- Hooks live at `hooks/hooks.json` in the plugin root, or inline in `plugin.json`.
- Schema: `{"hooks": {"PostToolUse": [{"matcher": "Write|Edit", "hooks": [{"type": "command",
  "command": "\"${CLAUDE_PLUGIN_ROOT}\"/scripts/x.sh"}]}]}}`
- `${CLAUDE_PLUGIN_ROOT}`, `${CLAUDE_PLUGIN_DATA}` and `${CLAUDE_PROJECT_DIR}` are
  substituted in hook `command` values. Quote them — paths may contain spaces.
- **`PostToolUse` exit code 2 is non-blocking; stderr is shown to Claude.** That is exactly
  the desired behavior: the tool already ran, and the agent sees the finding and fixes it.
- Hook stdin is the event JSON; the edited path is at `.tool_input.file_path`.

**reviewdog**
- Reporters: `local`, `github-pr-check`, `github-pr-review`, `github-check`,
  `github-annotations`. **Code suggestions work only on `github-pr-review`** (and
  `gitlab-mr-discussion`).
- Filter modes: `added` (default — added/modified lines), `diff_context`, `file`, `nofilter`.
- Input formats `-f=`: `errorformat`, `checkstyle`, `sarif`, `rdjson`, `rdjsonl`, `diff`.
- Exit code is 0 regardless of findings unless `-fail-level=[any|info|warning|error]` is set.

## 7. Out of scope

- **Fixing the existing backlog — absolutely, in any gate.** Surface the findings and stop
  there. Do not rename a variable, rewrite a comment, or delete a header in `arexperience`
  or anywhere else to make a rule pass. Whether the backlog is ever remediated is a separate
  decision; the tool for it is `readability-remediation`.
- **Renaming anything** (see D3).
- **An LLM review gate.** Nothing here catches "this comment restates the code", "this
  rationale is duplicated across two files", or "this name is not true" — those need a model
  on a PR. Adding `claude-code-action` later does not change this.
- **`cspell`** (see D10).
- **clang-tidy at the commit gate.** It needs an NDK `compile_commands.json`, which is
  disproportionate for arexperience's 4 C++ files. Ship clang-format; the README says
  plainly that clang-tidy is deferred at the commit gate rather than silently skipping it —
  it does run in CI (D14).

## 8. Verification

Commands that confirm the plugin still works after a change. None of these are one-time
build-acceptance checks — they're a regression checklist.

**Rules**
```
cd plugins/format-rules && ast-grep test          # every rule's fixtures still pass
grep -rn "^fix:" plugins/format-rules/rules/       # empty — no rule may rewrite (D3)
```

**Authoring hook**
```
bash plugins/format-rules/scripts/header-budget.sh <file>   # errors over 15 lines, warns over 10, silent otherwise
echo '{"tool_input":{"file_path":"<violating fixture>"}}' \
  | bash plugins/format-rules/scripts/scan-file.sh          # findings to stderr, exit 2
echo '{"tool_input":{"file_path":"<clean fixture>"}}' \
  | bash plugins/format-rules/scripts/scan-file.sh          # silent, exit 0
# with ast-grep renamed out of PATH: the above still exits 0, no error
```
Live check: install the plugin, open a session in a repo it's active in, write a violating
boolean (e.g. `val busy: Boolean = false`), confirm the finding reaches the agent and it
self-corrects unprompted.

**doctor**
```
bash plugins/format-rules/scripts/doctor.sh        # exits 0, names every tool present/missing
```

**init / update — always against a scratch copy, never a real working tree**
```
bash plugins/format-rules/scripts/init.sh <scratch-copy>
# confirm: .format-rules/{sgconfig.yml,rules/}, per-language stock configs wired into
# their real build files, lefthook.yml, .github/workflows/format-rules.yml
lefthook run pre-commit   # exits 0 on a clean tree, exits 1 on a TODO + val busy: Boolean
bash plugins/format-rules/scripts/update.sh <scratch-copy>   # no-ops when unchanged
```

**CI workflow**
```
actionlint plugins/format-rules/templates/format-rules.workflow.yml
ast-grep scan -c plugins/format-rules/sgconfig.yml --format sarif <target-repo> \
  | python3 -c "import json,sys;json.load(sys.stdin)"   # valid SARIF
```
Policy invariants that must hold on the CI template (D6):
- the number of `reviewdog` invocations equals the count of `filter-mode=nofilter`
- every `-fail-level` is `none`; no `-reporter=github-pr-review`
- no `filter-mode=added`, no `filter-mode=file`, no `-f=diff`
