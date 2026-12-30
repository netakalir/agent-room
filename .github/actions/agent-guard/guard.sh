set -euo pipefail

block() {
  echo "::error::agent-guard: $1"
  exit 1
}

[[ "${AGENTS_ENABLED:-}" == "true" ]] || block "agents are disabled (AGENTS_ENABLED is not 'true')"

[[ -n "${ACTOR:-}" ]] || block "no actor"
allowed="${AGENT_ACTORS:-}"
allowed=",${allowed//[[:space:]]/},"
[[ "$allowed" == *",$ACTOR,"* ]] || block "actor '$ACTOR' is not in AGENT_ACTORS"

if [[ "${IS_PULL_REQUEST:-false}" == "true" && "${HEAD_REPOSITORY:-}" != "${REPOSITORY:-}" ]]; then
  block "pull requests from forks never run agents"
fi

echo "agent-guard: '$ACTOR' is allowed"
