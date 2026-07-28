#!/usr/bin/env bash
# PostToolUse hook entry point. Reads the event JSON on stdin, formats the
# edited file, scans it with ast-grep and the header budget, and — for
# Python — ruff. Findings go to stderr and the script exits 2 so Claude sees
# and fixes them; a clean file exits 0 silently. A missing tool is degraded
# around, never reported as an error (doctor.sh is where that belongs).
set -u

plugin_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
event="$(cat)"

file_path=""
if command -v jq >/dev/null 2>&1; then
  file_path="$(printf '%s' "$event" | jq -r '.tool_input.file_path // empty' 2>/dev/null)"
elif command -v python3 >/dev/null 2>&1; then
  file_path="$(printf '%s' "$event" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except ValueError:
    data = {}
print(data.get("tool_input", {}).get("file_path", ""))
' 2>/dev/null)"
fi

[ -n "$file_path" ] && [ -f "$file_path" ] || exit 0

findings=""
add_finding() {
  [ -z "$1" ] && return
  findings="${findings}${findings:+$'\n'}$1"
}

# 1. Formatter — auto-fix, silent, best effort.
case "$file_path" in
  *.kt|*.kts)
    command -v ktfmt >/dev/null 2>&1 && ktfmt "$file_path" >/dev/null 2>&1
    ;;
  *.swift)
    command -v swift-format >/dev/null 2>&1 && swift-format -i "$file_path" >/dev/null 2>&1
    ;;
  *.rs)
    command -v rustfmt >/dev/null 2>&1 && rustfmt "$file_path" >/dev/null 2>&1
    ;;
  *.cpp|*.hpp|*.h|*.cc|*.cxx)
    command -v clang-format >/dev/null 2>&1 && clang-format -i "$file_path" >/dev/null 2>&1
    ;;
  *.ts|*.tsx)
    if command -v biome >/dev/null 2>&1; then
      biome format --write "$file_path" >/dev/null 2>&1
    elif command -v eslint >/dev/null 2>&1; then
      eslint --fix "$file_path" >/dev/null 2>&1
    fi
    ;;
  *.py)
    command -v ruff >/dev/null 2>&1 && ruff format "$file_path" >/dev/null 2>&1
    ;;
esac

# 2. ast-grep — the repo's vendored config wins once init has run (D4).
git_root="$(git -C "$(dirname "$file_path")" rev-parse --show-toplevel 2>/dev/null || true)"
if [ -n "$git_root" ] && [ -f "$git_root/.format-rules/sgconfig.yml" ]; then
  sg_config="$git_root/.format-rules/sgconfig.yml"
else
  sg_config="$plugin_root/sgconfig.yml"
fi

if command -v ast-grep >/dev/null 2>&1 && command -v jq >/dev/null 2>&1; then
  ast_grep_findings="$(
    ast-grep scan -c "$sg_config" "$file_path" --json 2>/dev/null |
      jq -r '.[] | "\(.file):\(.range.start.line + 1):\(.range.start.column + 1): \(.message)"' 2>/dev/null
  )"
  add_finding "$ast_grep_findings"
fi

# 3. Header budget.
add_finding "$("$plugin_root/scripts/header-budget.sh" "$file_path" 2>/dev/null)"

# 4. ruff, Python only — the one stock linter fast enough for this gate (D5).
if [ "${file_path##*.}" = "py" ] && command -v ruff >/dev/null 2>&1; then
  add_finding "$(ruff check "$file_path" 2>/dev/null)"
fi

if [ -n "$findings" ]; then
  printf '%s\n' "$findings" >&2
  exit 2
fi

exit 0
