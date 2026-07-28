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

## Commands

| Command | What it does |
|---|---|
| `/format-rules-doctor` | Which enforcement tools are installed, and what to install for the rest |

## Install

Add this plugin from the marketplace, then run `/format-rules-doctor` to see
what's already on your machine. No tool listed there is required to start
using format-rules — every gate degrades silently around whatever is
missing, and doctor is where that gets reported.
