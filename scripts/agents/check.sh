#!/usr/bin/env bash
set -euo pipefail
unset CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY GH_TOKEN GITHUB_TOKEN

mode="${1:-check}"
root="$(git rev-parse --show-toplevel)"

cd "$root/backend"
if [[ "$mode" == "format" ]]; then
  uv run --locked ruff check --fix .
  uv run --locked ruff format .
else
  uv run --locked ruff check .
  uv run --locked ruff format --check .
  uv run --locked pytest
fi

if [[ -f "$root/web/package.json" ]]; then
  cd "$root/web"
  if [[ "$mode" == "format" ]]; then
    pnpm run --if-present format
  else
    pnpm run --if-present lint
    pnpm run --if-present check
    pnpm run --if-present test
  fi
fi
