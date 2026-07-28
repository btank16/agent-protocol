---
description: Re-sync the current repo's vendored .format-rules/ rules from the plugin's current copy
---

Run update against the current repo:

```bash
bash "${CLAUDE_PLUGIN_ROOT}"/scripts/update.sh "$(git rev-parse --show-toplevel)"
```

This only re-syncs `.format-rules/sgconfig.yml` and `.format-rules/rules/` —
the ast-grep rules — from the plugin's current copy. It does not touch the
stock-linter templates or `lefthook.yml`; re-run `/format-rules-init` for
those.

Show the user the diff the script prints before it writes anything. If the
repo's `.format-rules/` is already current, the script writes nothing and
says so — report that plainly rather than implying an update happened.

If `.format-rules/` doesn't exist yet, the script exits with an error telling
the user to run `/format-rules-init` first — relay that message rather than
running init on their behalf.
