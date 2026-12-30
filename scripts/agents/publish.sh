#!/usr/bin/env bash
set -euo pipefail

: "${ROLE:?}" "${KEY:?}" "${REPOSITORY:?}" "${TOOLS:?}" "${GH_TOKEN:?}"

fail() {
  echo "::error::publish: $1"
  echo "$1" > .agent-output/failure.md
  exit 1
}

remote="https://github.com/$REPOSITORY.git"
remote_git() {
  git -c core.hooksPath=/dev/null -c credential.helper= \
    -c "credential.helper=!gh auth git-credential" "$@"
}

[[ -f .agent-output/blocked.md ]] && fail "$(cat .agent-output/blocked.md)"

branch="$(git branch --show-current)"
if [[ -n "${PR_BRANCH:-}" ]]; then
  [[ "$branch" == "$PR_BRANCH" ]] || fail "the agent left the pull request branch"
  remote_git fetch "$remote" "$PR_BRANCH"
  base="$(git rev-parse FETCH_HEAD)"
else
  [[ "$branch" =~ ^(feat|bugfix|chore)/$KEY-[a-z0-9-]+$ ]] || fail "bad branch name '$branch'"
fi
remote_git fetch "$remote" main
main_sha="$(git rev-parse FETCH_HEAD)"
base="${base:-$main_sha}"

git rebase --autostash "$base" || fail "rebase conflict with $base"
[[ "$(git rev-list --count "$base..HEAD")" -gt 0 ]] || fail "the agent made no commits"

python3 -I "$TOOLS/path_guard.py" --role "$ROLE" --base "$base" --head HEAD \
  --size-base "$main_sha" || fail "path-guard rejected the changes"

remote_git push "$remote" "HEAD:refs/heads/$branch"

if [[ -n "${PR_BRANCH:-}" ]]; then
  python3 -I "$TOOLS/jira.py" comment "$KEY" "Pushed a fix for the review of $branch."
  exit 0
fi

[[ -s .agent-output/pr-title.txt && -s .agent-output/pr-body.md ]] || fail "missing PR text"
title="$(head -n 1 .agent-output/pr-title.txt)"
[[ "$title" == "$KEY: "* ]] || fail "the PR title must start with '$KEY: '"

url="$(gh pr create --repo "$REPOSITORY" --base main --head "$branch" \
  --title "$title" --body-file .agent-output/pr-body.md)"

python3 -I "$TOOLS/jira.py" comment "$KEY" \
  "Branch: $branch
Pull request: $url"
python3 -I "$TOOLS/jira.py" transition "$KEY" "In Review"

required="$(
  gh api "repos/$REPOSITORY/branches/main" \
    --jq '.protection.required_status_checks.contexts // [] | .[]'
  gh api "repos/$REPOSITORY/rules/branches/main" \
    --jq '.[] | select(.type == "required_status_checks")
      | .parameters.required_status_checks[].context'
)"
for check in path-guard bug-hunter architect; do
  if ! grep -qx "$check" <<< "$required"; then
    echo "::warning::auto-merge not enabled: '$check' is not a required check on main"
    exit 0
  fi
done
gh pr merge "$url" --auto --rebase
