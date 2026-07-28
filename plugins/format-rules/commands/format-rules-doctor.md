---
description: Report which formatting and linting tools format-rules can use, and how to install the ones that are missing
---

Run the check:

```bash
bash "${CLAUDE_PLUGIN_ROOT}"/scripts/doctor.sh
```

Report the result to the user: every tool it checked, whether each is present
or missing, and the install command for whatever is missing. This only
reports — it does not install anything, and it always exits 0.

Missing tools are not a blocker for using format-rules; gates that depend on a
missing tool degrade silently rather than failing. Say so if asked why nothing
broke.
