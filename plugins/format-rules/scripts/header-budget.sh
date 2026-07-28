#!/usr/bin/env bash
# Counts the leading comment block of a file and flags it against the
# CLAUDE.md file-header budget (warn over 10 lines, error over 15). Handles
# //, #, /* */ and """ / ''' — the comment styles used across the six target
# languages. Prints one finding in `path:line:col: message` form; silent and
# exit 0 when there is no header or it is within budget.
set -u

file="${1:-}"
[ -n "$file" ] && [ -f "$file" ] || exit 0

count=0
mode="scan"
line_no=0

while IFS= read -r line || [ -n "$line" ]; do
  line_no=$((line_no + 1))
  trimmed="${line#"${line%%[![:space:]]*}"}"

  case "$mode" in
    block)
      count=$((count + 1))
      case "$trimmed" in
        *'*/'*) mode="stop" ;;
      esac
      continue
      ;;
    docstring)
      count=$((count + 1))
      case "$trimmed" in
        *"$quote"*) mode="stop" ;;
      esac
      continue
      ;;
    stop)
      break
      ;;
  esac

  if [ -z "$trimmed" ]; then
    [ "$count" -eq 0 ] && continue
    break
  fi

  if [ "$line_no" -eq 1 ]; then
    case "$trimmed" in
      '#!'*) continue ;;
    esac
  fi

  case "$trimmed" in
    '//'*)
      count=$((count + 1))
      ;;
    '/*'*)
      count=$((count + 1))
      case "$trimmed" in
        *'*/'*) ;;
        *) mode="block" ;;
      esac
      ;;
    '#'*)
      count=$((count + 1))
      ;;
    '"""'*|"'''"*)
      quote="${trimmed%"${trimmed#???}"}"
      count=$((count + 1))
      rest="${trimmed#???}"
      case "$rest" in
        *"$quote"*) ;;
        *) mode="docstring" ;;
      esac
      ;;
    *)
      break
      ;;
  esac
done < "$file"

if [ "$count" -gt 15 ]; then
  echo "$file:1:1: file header is $count lines — hard cap is 15, budget is 10 (CLAUDE.md File Headers)"
elif [ "$count" -gt 10 ]; then
  echo "$file:1:1: file header is $count lines — budget is 10 (CLAUDE.md File Headers)"
fi

exit 0
