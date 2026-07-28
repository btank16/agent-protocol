#!/usr/bin/env bash
# Reports which enforcement tools format-rules can use. Never gates — always exits 0.
set -u

report() {
  local name="$1" binary="$2" install="$3"
  if command -v "$binary" >/dev/null 2>&1; then
    printf 'present  %-14s %s\n' "$name" "$(command -v "$binary")"
  else
    printf 'missing  %-14s install: %s\n' "$name" "$install"
  fi
}

report "ast-grep"     "ast-grep"     "brew install ast-grep"
report "typos"        "typos"        "brew install typos-cli"
report "lefthook"     "lefthook"     "brew install lefthook"
report "ruff"         "ruff"         "brew install ruff"
report "biome"        "biome"        "npm install --global @biomejs/biome"
report "eslint"       "eslint"       "npm install --global eslint"
report "ktfmt"        "ktfmt"        "brew install ktfmt"
report "ktlint"       "ktlint"       "brew install ktlint"
report "swift-format" "swift-format" "brew install swift-format"
report "clang-format" "clang-format" "brew install clang-format"
report "rustfmt"      "rustfmt"      "rustup component add rustfmt"
report "detekt"       "detekt"       "brew install detekt"

exit 0
