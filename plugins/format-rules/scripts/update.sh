#!/usr/bin/env bash
# Re-syncs <target>/.format-rules/{sgconfig.yml,rules/} from the plugin's current copy
# (D4) — the ast-grep rules only; the stock-linter templates and lefthook.yml are
# init's job, not update's. Shows the diff before writing; writes nothing when there
# isn't one.
set -euo pipefail

plugin_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${1:?usage: update.sh <target-repo>}"
target="$(cd "$target" && pwd)"
format_rules_dir="$target/.format-rules"

if [ ! -d "$format_rules_dir" ]; then
  echo "no $format_rules_dir — run /format-rules-init first" >&2
  exit 1
fi

plugin_snapshot="$(mktemp -d)"
trap 'rm -rf "$plugin_snapshot"' EXIT
cp "$plugin_root/sgconfig.yml" "$plugin_snapshot/sgconfig.yml"
cp -R "$plugin_root/rules" "$plugin_snapshot/rules"

if diff_output="$(diff -ru "$format_rules_dir/sgconfig.yml" "$plugin_snapshot/sgconfig.yml" 2>&1; diff -ru "$format_rules_dir/rules" "$plugin_snapshot/rules" 2>&1)" && [ -z "$diff_output" ]; then
  echo "$format_rules_dir is already up to date with $plugin_root — nothing written"
  exit 0
fi

printf '%s\n' "$diff_output"
echo
rm -rf "$format_rules_dir/rules"
cp "$plugin_snapshot/sgconfig.yml" "$format_rules_dir/sgconfig.yml"
cp -R "$plugin_snapshot/rules" "$format_rules_dir/rules"
echo "updated $format_rules_dir"
