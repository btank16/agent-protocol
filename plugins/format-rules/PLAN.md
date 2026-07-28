# format-rules — implementation specification

> **Audience.** Each phase below is executed by a fresh Claude Code agent (Sonnet) with no
> memory of the conversation that produced this document. The Preface is the complete
> context; a phase agent should need nothing outside this file and the repositories it
> names. Read the Preface in full before starting any phase.

---

# PREFACE

## 1. What is being built and why

`/Users/blaketanski/code/github/agent-protocol/CLAUDE.md` states naming and comment rules
for this user's code. Today they are enforced only by an agent remembering them, so they
decay as context fills — that is the failure being fixed.

`format-rules` is a Claude Code plugin that moves enforcement off memory and onto tooling,
at the earliest gate that can decide each rule:

1. **Authoring gate** — a `PostToolUse` hook runs a fast scan on every file the agent
   writes and feeds findings back as stderr, so the agent fixes them before you see them.
2. **Commit gate** — lefthook runs formatters and fast linters on staged files.
3. **PR gate** — CI runs the slow linters and posts findings inline via reviewdog.

This is **prevention**, not cleanup. Fixing the existing backlog is explicitly out of scope
(see §7).

## 2. Repository context

**`/Users/blaketanski/code/github/agent-protocol`** — a Claude Code plugin marketplace.

```
.claude-plugin/marketplace.json    registry; every plugin needs an entry
CLAUDE.md                          the rules being enforced (§4)
plugins/flight-finder/             existing plugin — reference for structure
plugins/readability-remediation/   existing plugin — LEAVE UNTOUCHED (§3)
plugins/format-rules/              ← what you are building
```

`format-rules/` sits under `plugins/`, alongside `flight-finder` and `readability-remediation` —
same distribution mechanism (a `.claude-plugin/plugin.json`, registered in `marketplace.json`,
installed the same way), so it lives in the same place. Its `marketplace.json` entry is
`"source": "./plugins/format-rules"`.

**`/Users/blaketanski/code/github/arexperience`** — "Chameleon", the real polyglot repo used
to validate rules. Surveyed composition (330 tracked files):

| Language | Files | Location |
|---|---|---|
| Kotlin | 159 | `android/` — native Compose Galaxy XR app, standalone Gradle |
| TypeScript/TSX | 48 | `web/` — Next.js 16, App Router; npm workspace |
| Python | 15 | `android/analysis/` — has `requirements.txt`, **no pyproject.toml** |
| Kotlin script | 6 | Gradle build files |
| C++ | 4 | `android/xr-openxr/src/main/cpp/` |
| Swift | 0 | — |
| Rust | 0 | — |

Existing lint configuration: **`web/eslint.config.mjs` only** (flat config, eslint-config-next
core-web-vitals + typescript). There is no detekt, no ktlint, no ruff config, no clang-tidy,
no `.editorconfig`, no lefthook/pre-commit, and **no `.github/workflows` directory at all**.
Gradle uses a version catalog at `android/gradle/libs.versions.toml`.

## 3. Relationship to `readability-remediation`

Do not modify, delete, or refactor `plugins/readability-remediation`. It is a *remediation*
tool (finds existing problems, applies renames through each language's refactoring engine,
locks cross-language contracts like JNI symbols and wire keys). `format-rules` is a
*prevention* tool. They coexist. If a phase seems to require changing it, stop and ask.

## 4. The rules being enforced

From `agent-protocol/CLAUDE.md`. Quoted here because phase agents must not have to guess.

**Naming**
1. Call things what they are — descriptive, avoid abbreviations unless self-explanatory.
   Variables/classes are nouns, functions/methods are verbs. Pronounceable. Name length
   proportional to scope.
2. Booleans are the exception to noun/verb — name them as the assertion they make:
   `isRecording`, `hasPts`, `muxerStarted`.
3. Define ambiguous names — if a name is confusing and cannot be named what it is, leave a
   comment. Prioritize intuitive naming over comments.
4. External API convention beats our rules at the boundary.
5. Limit single-letter or short (≤3 char) names — reserved for short-lived loop variables
   (`x`, `i`) or unit abbreviations (`s` for seconds).

**Comments for humans**
1. Comments must NOT duplicate the code; good comments do not excuse unclear code.
2. Comments only add context or explain choices that naming and structure cannot express.
3. Comments require maintenance — revise or remove misleading or out-of-date comments.

**Comments for agents**
1. Always remove references to plans or progress markers when done authoring code.
2. Rationale longer than ~3 lines goes in the module README or `docs/`, with a one-line
   pointer at the code. Never write the same rationale into two source files.
3. Session narrative belongs in the commit message, not the source.
4. Before changing a tuned constant, run `git log -L <start>,<end>:<file>`.

**File headers** — opt-in. Slots in order, only Role required: Role, Boundary, Invariant,
Pointer. Budget 10 lines, hard cap 15. Never include author, date, version, change log,
filename, copyright, or dependency lists.

## 5. Design decisions — settled, do not relitigate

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

**D5. Gate assignment is decided by run cost, not rule importance.** `ast-grep scan`, `ruff` and
`typos` are single-binary, no project context, milliseconds — they run on every `Edit`.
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

**D7. Every rule starts at `warning` severity.** Promote to `error` per rule only after
Phase 3 measures its false-positive rate on real code. Reversing that order teaches people
to bypass the linter.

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

## 6. Verified technical facts

These were confirmed against current documentation. Do not re-research; do not assume
otherwise without evidence.

**ast-grep**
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

- **Fixing the existing backlog — absolutely, in any phase.** Surface the findings and stop
  there. Do not rename a variable, rewrite a comment, or delete a header in `arexperience`
  or anywhere else to make a rule pass. A phase whose output is "and I cleaned up 40
  violations" has failed that phase. Whether the backlog is ever remediated is a separate
  decision, made later, with the counts from Phase 3 in hand; the tool for it is
  `readability-remediation`.
- **Renaming anything** (see D3).
- **An LLM review gate.** Nothing here catches "this comment restates the code", "this
  rationale is duplicated across two files", or "this name is not true" — those need a model
  on a PR. Adding `claude-code-action` later does not change this plan.
- **`cspell`** (see D10).
- **clang-tidy at the commit gate.** It needs an NDK `compile_commands.json`, which is
  disproportionate for arexperience's 4 C++ files. Ship clang-format; say plainly in the
  README that clang-tidy is deferred rather than silently skipping it.

## 8. How phase agents must work

- **Follow `agent-protocol/CLAUDE.md` in everything you write.** This plugin enforces those
  rules; it must comply with them. In particular: no progress markers or plan references in
  committed code, no file headers unless they earn one, no comment that restates the code.
- Verify by running, not by inspection. Every acceptance criterion below is a command.
- If a design decision in §5 appears wrong once you have evidence, **stop and report it**
  rather than quietly deviating.
- End each phase with a commit. Session narrative — what you tried, what you rejected —
  goes in the commit message, never in the source.
- Do not start a later phase's work. Phases are context boundaries on purpose.

---

# PHASE 0 — Plugin skeleton and doctor

**Goal.** A registered, installable plugin that can report which tools are present.

**Build**

```
plugins/format-rules/
  .claude-plugin/plugin.json     name "format-rules", version 0.1.0, author blaketanski
  PLAN.md                        ← copy this document here verbatim
  README.md                      what it is, the three gates, install
  scripts/doctor.sh
  commands/format-rules-doctor.md
```

`plugin.json` follows `plugins/flight-finder/.claude-plugin/plugin.json` for shape.

Append to `.claude-plugin/marketplace.json`:
`{"name": "format-rules", "source": "./plugins/format-rules", "description": "..."}`

`scripts/doctor.sh` checks each tool and prints present/missing plus a one-line install
command. Tools: `ast-grep`, `typos`, `lefthook`, `ruff`, `biome` or `eslint`,
`ktfmt`/`ktlint`, `swift-format`, `clang-format`, `rustfmt`, `detekt`. Exit 0 always —
doctor reports, it does not gate. Model the honest-reporting tone on
`plugins/readability-remediation/README.md`.

**Acceptance criteria**
1. `python3 -c "import json;json.load(open('plugins/format-rules/.claude-plugin/plugin.json'))"` succeeds.
2. `python3 -c "import json;json.load(open('.claude-plugin/marketplace.json'))"` succeeds and
   contains three plugins.
3. `bash plugins/format-rules/scripts/doctor.sh` runs, exits 0, and names every tool above as
   present or missing with an install line for each missing one.
4. `plugins/format-rules/PLAN.md` exists and is byte-identical to this document.
5. Nothing under `plugins/` was modified: `git status --porcelain plugins/` is empty.

---

# PHASE 1 — The ast-grep rule set

**Goal.** Three rules across six languages, each proven by its own test.

**Build**

```
plugins/format-rules/
  sgconfig.yml            ruleDirs: [./rules]   testConfigs: [{testDir: ./tests/rules}]
  rules/
    boolean-not-assertion.yml
    banned-header-field.yml
    progress-marker.yml
  tests/rules/            ast-grep test fixtures, one per rule per language
```

Rule conventions: `id` matches the filename; `severity: warning` for all three (D7);
`message` states the rule in the user's own vocabulary, e.g. *"Name a boolean as the
assertion it makes — isReady, hasFrames"*; add a `note` pointing at the CLAUDE.md rule number.

**`boolean-not-assertion`** — annotated declarations only (D9). One `rule:` block per
language, same `id`, separated by `---`. Accepted prefixes: `is`, `has`, `are`, `can`,
`should`, `did`, `will`, `was`, plus a past-participle form like `muxerStarted` (the
CLAUDE.md example) — decide how to express that and document the choice in the README.

Sketch — **shape only, not verified; `ast-grep test` is the authority**:

```yaml
id: boolean-not-assertion
language: Kotlin
severity: warning
message: Name a boolean as the assertion it makes — isReady, hasFrames, muxerStarted
rule:
  all:
    - any:
        - pattern: val $NAME: Boolean
        - pattern: var $NAME: Boolean
    - not:
        has:
          field: name
          regex: '^(is|has|are|can|should|did|will|was)[A-Z]'
```

Remember: no lookahead in the regex engine (§6) — invert with `not:`.

**`banned-header-field`** — comment text matching `Author:`, `@author`, `Date:`, `Version:`,
`Copyright`, `(c) 20NN`, changelog headings, and a filename restatement. Per CLAUDE.md,
git already holds all of it.

**`progress-marker`** — comment text matching `Phase N`, `Step N`, `WIP`, `TODO`, `FIXME`,
`TBD`, `for now`. Per CLAUDE.md "Comments for agents" rule 1.

Write the test fixtures first. Every language needs a violating case and a passing case,
including at least one near-miss that must NOT fire (e.g. `isEmpty` passes; a `TODO` inside
a string literal rather than a comment must not fire).

**Acceptance criteria**
1. `cd plugins/format-rules && ast-grep test` passes with zero failures.
2. Every rule has at least one positive and one negative test case in all six languages —
   36 cases minimum. Verify by count, not by eye.
3. `ast-grep scan -c plugins/format-rules/sgconfig.yml plugins/format-rules/tests/rules/` reports
   findings only in files whose name marks them as violating.
4. `ast-grep scan -c plugins/format-rules/sgconfig.yml <any clean dir>` exits 0.
5. No rule uses `fix:` or `--rewrite` (D3). Verify: `grep -rn "^fix:" plugins/format-rules/rules/`
   returns nothing.

---

# PHASE 2 — Header budget, dispatch script, and the hook

**Goal.** The authoring gate works end to end: the agent writes a bad file and sees the
finding without being told.

**Build**

```
plugins/format-rules/
  scripts/header-budget.sh    leading comment-block line count
  scripts/scan-file.sh        dispatch by extension
  hooks/hooks.json
```

**`header-budget.sh <file>`** — reads the leading comment run (the block before the first
`package`/`import`/`#include`/code line), counts its lines, warns over 10 and errors over 15
(CLAUDE.md file-header budget). Must handle `//`, `#`, `/* */` and `"""`. Emits one line per
finding in `path:line:col: message` form so reviewdog's errorformat can read it later.

**`scan-file.sh <file>`** — the hook's entry point. In order:
1. Run the formatter for the extension if installed (auto-fix, silent).
2. Locate the config: `<git-root>/.format-rules/sgconfig.yml` if it exists, else
   `${CLAUDE_PLUGIN_ROOT}/sgconfig.yml` (D4). Run `ast-grep scan -c <config> <file> --json`.
3. Run `header-budget.sh <file>`.
4. For `.py` only, run `ruff check <file>` — the one stock linter fast enough for this gate (D5).

If there are findings, print them human-readably to **stderr** and **exit 2**. Otherwise
exit 0 silently. Never exit non-zero for a missing tool — degrade and stay quiet, doctor is
where missing tools are reported.

**`hooks/hooks.json`** — `PostToolUse`, matcher `Write|Edit`, command
`"${CLAUDE_PLUGIN_ROOT}"/scripts/scan-file.sh`. The script reads the event JSON on stdin and
takes the path from `.tool_input.file_path` (§6). Guard against the path being absent or a
file type nothing handles.

**Acceptance criteria**
1. `bash plugins/format-rules/scripts/header-budget.sh` on a hand-made 20-line-header file
   reports an error; on an 8-line header, nothing; on a file with no header, nothing.
2. `echo '{"tool_input":{"file_path":"<violating fixture>"}}' | bash plugins/format-rules/scripts/scan-file.sh`
   prints findings to stderr and exits 2.
3. The same command on a clean fixture prints nothing and exits 0.
4. With `ast-grep` renamed out of PATH, the same command still exits 0 and does not error.
5. `hooks/hooks.json` parses as JSON and every `command` path exists relative to the plugin root.
6. **Live test.** Install the plugin, open a session in `../arexperience`, add
   `val busy: Boolean = false` to a Kotlin file, and confirm the finding reaches the agent
   and it corrects the name unprompted. Record the transcript excerpt in the phase commit
   message.

---

# PHASE 3 — Validate against arexperience and set severities

**Goal.** Replace assumption with measurement. Rules written against no codebase are fiction.

**Do**

1. `ast-grep scan -c plugins/format-rules/sgconfig.yml ../arexperience --json` plus `header-budget.sh`
   across the same tree.
2. For each rule, record the hit count. Hand-classify a sample of at least 20 hits per rule
   (or all of them if fewer) as true or false positive.
3. Write `plugins/format-rules/VALIDATION.md`: a per-rule table of hit count, sample size,
   false-positive count, and a short note on what the false positives had in common.
4. Adjust rules to kill systematic false positives. Then promote to `severity: error` only
   the rules whose sampled false-positive rate is 0 (D7). Everything else stays `warning`.
5. Record honestly in `README.md` that **Swift and Rust rules ship unvalidated** — the
   target repo has zero files in both. Their only coverage is the Phase 1 fixtures.

Known-good signal to check your work against: `git grep -nE '(val|var) [a-zA-Z_]+: Boolean'`
in arexperience surfaces `ready`, `available`, `synced`, `busy`, `done`, `signUp`,
`smsConsent`, `reliable`, `allIntra` as violations and `hasManifest`, `hasPts`, `hasOverlap`,
`isEmpty` as passes. If your rule disagrees with that, the rule is wrong.

**Acceptance criteria**
1. `plugins/format-rules/VALIDATION.md` exists with a row per rule: hit count, sample size, FP count,
   FP rate, notes.
2. Every rule at `severity: error` has a measured FP rate of 0 in its sample; every rule with
   any FP is at `warning`.
3. Re-running `ast-grep test` after tuning still passes.
4. `README.md` names Swift and Rust as unvalidated, in those words.
5. arexperience is unmodified: `git -C ../arexperience status --porcelain` is empty.

---

# PHASE 4 — init and update commands, stock linter templates

**Goal.** One command sets up a target repo's commit gate.

**Build**

```
plugins/format-rules/
  templates/
    detekt.yml  ruff.toml  .clang-tidy  eslint.format-rules.mjs
    swiftlint.yml  clippy.toml
    lefthook.yml
  commands/format-rules-init.md
  commands/format-rules-update.md
```

`format-rules-init` copies `sgconfig.yml` + `rules/` into `<repo>/.format-rules/`, then writes
the stock linter configs for the languages actually present in that repo, then `lefthook.yml`.
`format-rules-update` re-syncs `.format-rules/` from the plugin and shows a diff before writing.

Stock configs enable **only** what ast-grep does not own (D1, D2):

| Language | Enable | Explicitly disable |
|---|---|---|
| Kotlin | detekt naming ruleset, `BooleanPropertyNaming`, `VariableMinLength`, `FunctionNameMinLength` | `ForbiddenComment` |
| TypeScript | `@typescript-eslint/naming-convention` (boolean prefix; needs `projectService`), `id-length`, `unicorn/prevent-abbreviations` | `no-warning-comments` |
| Python | ruff `N`, `ERA001`, `D` | `FIX`, `TD` |
| C++ | `readability-identifier-naming`, `readability-identifier-length` | — |
| Swift | SwiftLint `identifier_name` | `todo` |
| Rust | clippy `min_ident_chars` | — |

Short-name thresholds must agree across all six configs — CLAUDE.md says ≤3 characters. State
that number once in the README and reference it from each template comment.

For arexperience specifically, init must produce: a guard block appended to
`web/eslint.config.mjs` (flat config, array-based), a detekt alias in
`android/gradle/libs.versions.toml` plus the plugin in `android/build.gradle.kts`, a **new**
`android/analysis/ruff.toml` (that project has `requirements.txt` and no pyproject), and
`lefthook.yml` at the repo root. Ship clang-format only; clang-tidy is deferred (§7).

**Acceptance criteria**
1. Run init against a scratch clone or copy of arexperience — never the working tree. Confirm
   each file above is created or amended.
2. `npx eslint --print-config web/app/page.tsx` in the scratch copy resolves without error and
   shows `naming-convention` active.
3. `ruff check --config android/analysis/ruff.toml android/analysis/` runs without a config error.
4. `lefthook run pre-commit` in the scratch copy passes on a clean tree and fails on a file
   deliberately given a `TODO` comment and a `val busy: Boolean`.
5. `format-rules-update` on an unchanged `.format-rules/` reports no diff and writes nothing.
6. Every template's disabled-rule list matches the table above. Verify by grep, not by eye.

---

# PHASE 5 — CI workflow and reviewdog

**Goal.** The PR gate. Every finding in the repository is visible; nothing fails; nothing is
fixed (D6).

**Build** `plugins/format-rules/templates/format-rules.workflow.yml`, written into a target repo by
init as `.github/workflows/format-rules.yml`. arexperience has no `.github/workflows`
directory at all, so this is new infrastructure there — say so in the init output.

Shape:

```yaml
permissions:
  contents: read
  checks: write
  security-events: write        # required for the SARIF upload

- uses: reviewdog/action-setup@v1

- run: ast-grep scan -c .format-rules/sgconfig.yml --format sarif . > ast-grep.sarif || true

# authoritative full report — whole repo, no filter, browsable in the Security tab
- uses: github/codeql-action/upload-sarif@v3
  with: { sarif_file: ast-grep.sarif }

# convenience PR view; Checks annotations can land outside the diff
- run: reviewdog -f=sarif -name=format-rules
         -reporter=github-pr-check -filter-mode=nofilter -fail-level=none < ast-grep.sarif

# per-rule counts, readable without leaving the run
- run: ast-grep scan -c .format-rules/sgconfig.yml --json . | <count by rule id> >> $GITHUB_STEP_SUMMARY

- run: ./gradlew detekt --continue || true
- run: reviewdog -f=checkstyle -name=detekt -filter-mode=nofilter -fail-level=none
         < android/build/reports/detekt/detekt.xml
```

Per-tool input format (§6): ast-grep → `sarif`; detekt → `checkstyle`; ESLint →
`eslint-formatter-rdjson` → `rdjson`; clippy → `--message-format=json` → `rdjson`;
clang-tidy → `errorformat` with `%f:%l:%c: %m`.

Four settings are load-bearing and must not be changed without re-reading D6:
- `-filter-mode=nofilter` on every reviewdog invocation — the whole repository is reported,
  not just the diff.
- `-fail-level=none` on every reviewdog invocation — nothing fails the build.
- `-reporter=github-pr-check`, **not** `github-pr-review`. The review API cannot attach a
  comment outside the PR diff, so under `nofilter` it would silently drop the backlog.
- The SARIF upload is the authoritative report, because GitHub truncates check annotations.

Every linter step ends `|| true`. No linter exit code gates the job.

Do not use reviewdog's `-f=diff` suggestion mode anywhere in this workflow. It exists to
offer one-click fixes, and this phase fixes nothing (§7).

**Acceptance criteria**
1. `actionlint` (or `npx action-validator`) passes on the generated workflow.
2. `grep -c 'filter-mode=nofilter'` equals the number of reviewdog invocations; the workflow
   contains no `filter-mode=added`, no `filter-mode=file`, and no `-f=diff`.
3. Every `-fail-level` in the workflow is `none`; no `-reporter=github-pr-review`.
4. The workflow contains a `github/codeql-action/upload-sarif` step and declares
   `security-events: write`.
5. `ast-grep scan -c .format-rules/sgconfig.yml --format sarif ../arexperience > ast-grep.sarif` produces
   SARIF that `python3 -c "import json;json.load(open('ast-grep.sarif'))"` accepts, and the run
   leaves `git -C ../arexperience status --porcelain` empty.
6. README states plainly that CI reports the entire backlog, blocks nothing, and that no
   agent should remediate it.

---

# Definition of done

- `bash plugins/format-rules/scripts/doctor.sh` reports the full toolchain.
- `cd plugins/format-rules && ast-grep test` passes.
- The live hook test from Phase 2 is reproducible.
- `VALIDATION.md` carries measured false-positive rates, and Swift/Rust are labelled
  unvalidated.
- Init produces a working commit gate and CI workflow in a scratch copy of arexperience.
- `plugins/readability-remediation` and `plugins/flight-finder` are untouched.
- Nothing in `plugins/format-rules/` violates the rules in `agent-protocol/CLAUDE.md`.

---

# CHANGELOG

**2026-07-28, during Phase 1 — `sg` replaced with `ast-grep` throughout this document.**

Homebrew installed ast-grep 0.45.0 (released 2026-07-23) while building Phase 1. As of
that release, the `sg` binary is deprecated: it collides with the pre-existing Linux
`sg` command from `shadow-utils` (run-as-different-group), which ships in the base
system on many distros, so installing ast-grep was silently overwriting it. `sg` still
works today — it prints a one-time warning to stderr and behaves identically otherwise —
but upstream is steering all usage to the canonical `ast-grep` binary name, which ships
side by side with identical subcommands and flags.

This is a factual correction, not a design change: every `sg` command in this plan
(`sg scan`, `sg test`, `-c sgconfig.yml`, etc.) was re-verified under `ast-grep` and
produces identical output, exit codes, and JSON. The one concrete reason this had to be
fixed rather than left as a style preference: Phase 2's `scan-file.sh` must be silent on
stderr for a clean file, and `sg`'s deprecation banner would have broken that on every
invocation. `ast-grep` prints nothing extra.

`doctor.sh` (Phase 0) had the same bug: `report "ast-grep" "sg" ...` displayed the
name `ast-grep` but actually checked `command -v sg`. Fixed to check `ast-grep`
directly.
