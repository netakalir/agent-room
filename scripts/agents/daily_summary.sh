#!/usr/bin/env bash
set -euo pipefail

: "${REPOSITORY:?}" "${TOOLS:?}" "${GH_TOKEN:?}" "${JIRA_PROJECT:?}" "${OWNER:?}"

label="agent-summary"
title="Agent daily summary"
since="$(date -u -d '1 day ago' +%Y-%m-%dT%H:%M:%SZ)"

merged="$(gh pr list --repo "$REPOSITORY" --state merged --limit 50 \
  --search "merged:>=$since" --json number,title --jq '.[] | "- #\(.number) \(.title)"')"
stuck="$(python3 -I "$TOOLS/jira.py" search \
  "project = \"$JIRA_PROJECT\" AND labels = needs-human AND status != Done" |
  awk -F '\t' 'NF { print "- " $1 " " $4 }')"
sprint="$(grep '^sprint:' .agent-output/report.md 2>/dev/null || true)"
report="$(cat .agent-output/report.md 2>/dev/null || true)"

body="$(printf '## %s\n\n### PRs merged\n%s\n\n### Sprint changes\n%s\n\n### Needs human\n%s\n\n### All planner changes\n%s\n' \
  "$(date -u +%F)" "${merged:-none}" "${sprint:-none}" "${stuck:-none}" "${report:-none}")"

gh label create "$label" --repo "$REPOSITORY" --force --description "Daily summary of the agents"
issue="$(gh issue list --repo "$REPOSITORY" --label "$label" --state open --json number \
  --jq '.[0].number // empty')"
if [[ -z "$issue" ]]; then
  gh issue create --repo "$REPOSITORY" --title "$title" --label "$label" --assignee "$OWNER" \
    --body "$body"
else
  gh issue edit "$issue" --repo "$REPOSITORY" --body "$body"
  gh issue comment "$issue" --repo "$REPOSITORY" --body "$body"
fi
