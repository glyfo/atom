#!/usr/bin/env bash
set -euo pipefail

formula="${1:-glyfo/atom/atom}"

brew install "$formula"

expected_version="$(brew info --json=v2 "$formula" | python3 -c 'import json, sys; print(json.load(sys.stdin)["formulae"][0]["versions"]["stable"])')"
binary="$(command -v atom)"
expected_binary="$(brew --prefix)/bin/atom"

test "$binary" = "$expected_binary"
test "$(atom --version)" = "atom-cli $expected_version"

printf 'Homebrew link validation passed: %s\n' "$(atom --version)"
