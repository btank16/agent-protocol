---
description: Set up format-rules' commit and PR gates in the current repo — vendor the ast-grep rules, write stock-linter configs for the languages present, and write lefthook.yml and the CI workflow
---

Run init against the current repo:

```bash
bash "${CLAUDE_PLUGIN_ROOT}"/scripts/init.sh "$(git rev-parse --show-toplevel)"
```

This vendors `sgconfig.yml` + `rules/` into `.format-rules/` (so CI and every
contributor's authoring hook use the same rules, not whatever version ships
with the plugin at any given moment), writes a stock-linter config for each
language the repo actually has, writes `lefthook.yml` at the repo root for
the commit gate, and writes `.github/workflows/format-rules.yml` for the PR
gate — creating `.github/workflows/` if the repo doesn't have one yet.

Report the script's output to the user: what was created, what was already
wired up and left alone, and any warning (a language was detected but the
file init needed to hook into — `libs.versions.toml`, `eslint.config.mjs` —
wasn't found, so that language's stock config was skipped).

Tell the user to run `lefthook install` afterward to activate the commit
gate — init writes `lefthook.yml` but does not install the git hook itself.

If the target repo isn't a git repository, running init doesn't make sense —
say so and stop rather than guessing a directory.
