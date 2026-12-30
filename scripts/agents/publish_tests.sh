#!/usr/bin/env bash
set -euo pipefail

: "${REPOSITORY:?}" "${TOOLS:?}" "${GH_TOKEN:?}" "${PR:?}" "${BRANCH:?}" "${HEAD_SHA:?}"

if [[ -f .agent-output/findings.md ]]; then
  gh pr comment "$PR" --repo "$REPOSITORY" --body-file .agent-output/findings.md
fi

if [[ "$(git rev-list --count "$HEAD_SHA..HEAD")" == "0" ]]; then
  echo "No test changes"
  exit 0
fi

python3 -I "$TOOLS/path_guard.py" --role tester --base "$HEAD_SHA" --head HEAD \
  --size-base refs/remotes/origin/main

python3 -I "$TOOLS/api_commit.py" --repository "$REPOSITORY" --branch "$BRANCH" \
  --base "$HEAD_SHA" | gh api graphql --input -
