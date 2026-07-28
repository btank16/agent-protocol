#!/usr/bin/env bash
# Sets up a target repo's commit gate. Vendors sgconfig.yml + rules/ into
# .format-rules/ (D4), writes stock-linter configs for whichever languages the repo
# actually has (D1/D2 — only what ast-grep can't check), and writes lefthook.yml.
# Never renames anything (D3) and never touches an existing config beyond a small,
# marker-guarded insertion.
set -euo pipefail

plugin_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${1:?usage: init.sh <target-repo>}"
target="$(cd "$target" && pwd)"
edit="$plugin_root/scripts/_init_edit.py"

tracked() {
  if git -C "$target" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$target" ls-files
  else
    find "$target" \( -path '*/node_modules/*' -o -path '*/.git/*' -o -name build -o -name .gradle \) -prune -o -type f -print
  fi
}
files="$(tracked)"
has() { printf '%s\n' "$files" | grep -qE "$1"; }

format_rules_dir="$target/.format-rules"
mkdir -p "$format_rules_dir"
rm -rf "$format_rules_dir/rules"
cp "$plugin_root/sgconfig.yml" "$format_rules_dir/sgconfig.yml"
cp -R "$plugin_root/rules" "$format_rules_dir/rules"
echo "vendored sgconfig.yml + rules/ into $format_rules_dir"

# Kotlin — detekt's naming ruleset, wired into whichever Gradle project owns the
# repo's libs.versions.toml.
if has '\.kts?$'; then
  libs_versions_toml="$(find "$target" -path '*/gradle/libs.versions.toml' -not -path '*/node_modules/*' | head -1)"
  if [ -n "$libs_versions_toml" ]; then
    gradle_root="$(cd "$(dirname "$libs_versions_toml")/.." && pwd)"
    build_gradle_kts="$gradle_root/build.gradle.kts"
    cp "$plugin_root/templates/detekt.yml" "$format_rules_dir/detekt.yml"
    if [ -f "$build_gradle_kts" ]; then
      detekt_config_rel="\${rootDir}/$(python3 -c "import os;print(os.path.relpath('$format_rules_dir','$gradle_root'))")/detekt.yml"
      python3 -B "$edit" wire-detekt-gradle "$libs_versions_toml" "$build_gradle_kts" "$detekt_config_rel"
    else
      echo "warning: found $libs_versions_toml but no $build_gradle_kts — skipped wiring detekt's plugin block" >&2
    fi
  else
    echo "warning: Kotlin files present but no gradle/libs.versions.toml found — skipped detekt" >&2
  fi
fi

# TypeScript — typed naming-convention + unicorn, spread into the repo's flat ESLint
# config. Needs project type info (D5), so it belongs at commit/CI, not authoring.
if has '\.tsx?$'; then
  eslint_config="$(find "$target" -maxdepth 3 -name 'eslint.config.mjs' -not -path '*/node_modules/*' | head -1)"
  if [ -n "$eslint_config" ]; then
    cp "$plugin_root/templates/eslint.format-rules.mjs" "$format_rules_dir/eslint.format-rules.mjs"
    fragment_rel="$(python3 -c "import os;print(os.path.relpath('$format_rules_dir/eslint.format-rules.mjs','$(dirname "$eslint_config")'))")"
    python3 -B "$edit" wire-eslint-flat-config "$eslint_config" "$fragment_rel"
    package_json="$(dirname "$eslint_config")/package.json"
    [ -f "$package_json" ] && python3 -B "$edit" add-dev-dependency "$package_json" eslint-plugin-unicorn "^61.0.0"
  else
    echo "warning: TypeScript files present but no eslint.config.mjs found — skipped naming-convention/unicorn" >&2
  fi
fi

# Python — ruff's N/ERA001/D, one ruff.toml per Python project that doesn't already
# have ruff config of its own.
if has '\.py$'; then
  requirements_files="$(printf '%s\n' "$files" | grep -E '(^|/)requirements\.txt$' || true)"
  if [ -n "$requirements_files" ]; then
    while IFS= read -r req; do
      py_dir="$target/$(dirname "$req")"
      if [ ! -f "$py_dir/ruff.toml" ] && [ ! -f "$py_dir/.ruff.toml" ] \
        && ! { [ -f "$py_dir/pyproject.toml" ] && grep -q '\[tool.ruff\]' "$py_dir/pyproject.toml"; }; then
        cp "$plugin_root/templates/ruff.toml" "$py_dir/ruff.toml"
        echo "wrote $py_dir/ruff.toml"
      fi
    done <<<"$requirements_files"
  elif [ ! -f "$target/ruff.toml" ] && [ ! -f "$target/pyproject.toml" ]; then
    cp "$plugin_root/templates/ruff.toml" "$target/ruff.toml"
    echo "wrote $target/ruff.toml"
  fi
fi

# C++ — readability-identifier-naming/length. clang-format only; clang-tidy is
# deferred at the commit gate (§7 in SPEC.md) — .clang-tidy here is for CI and IDEs.
if has '\.(cpp|hpp|h|cc|cxx)$' && [ ! -f "$target/.clang-tidy" ]; then
  cp "$plugin_root/templates/.clang-tidy" "$target/.clang-tidy"
  echo "wrote $target/.clang-tidy"
fi

# Swift — identifier_name.
if has '\.swift$' && [ ! -f "$target/.swiftlint.yml" ]; then
  cp "$plugin_root/templates/swiftlint.yml" "$target/.swiftlint.yml"
  echo "wrote $target/.swiftlint.yml"
fi

# Rust — min_ident_chars threshold, at the nearest Cargo.toml if there is one.
if has '\.rs$'; then
  cargo_toml="$(find "$target" -maxdepth 3 -name Cargo.toml -not -path '*/node_modules/*' | head -1)"
  rust_root="$([ -n "$cargo_toml" ] && dirname "$cargo_toml" || echo "$target")"
  if [ ! -f "$rust_root/clippy.toml" ]; then
    cp "$plugin_root/templates/clippy.toml" "$rust_root/clippy.toml"
    echo "wrote $rust_root/clippy.toml"
  fi
fi

# Commit gate — formatters plus ast-grep/ruff/typos on staged files (D5). Always
# written; it's format-rules-owned, not hand-edited.
cp "$plugin_root/templates/lefthook.yml" "$target/lefthook.yml"
echo "wrote $target/lefthook.yml"

# PR gate — the whole-repo, nothing-blocks report (D6). Always written; it's
# format-rules-owned, not hand-edited.
workflows_dir="$target/.github/workflows"
[ -d "$workflows_dir" ] || echo "no $target/.github/workflows — creating it"
mkdir -p "$workflows_dir"
cp "$plugin_root/templates/format-rules.workflow.yml" "$workflows_dir/format-rules.yml"
echo "wrote $workflows_dir/format-rules.yml"

echo
echo "Run 'lefthook install' in $target to activate the commit gate."
