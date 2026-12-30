import subprocess

import pytest
from agent_scripts import REPO_ROOT

GUARD = REPO_ROOT / ".github/actions/agent-guard/guard.sh"
TRUSTED = {
    "AGENTS_ENABLED": "true",
    "AGENT_ACTORS": "netakalir, agent-room-builder[bot]",
    "ACTOR": "agent-room-builder[bot]",
    "REPOSITORY": "netakalir/agent-room",
    "IS_PULL_REQUEST": "false",
    "HEAD_REPOSITORY": "",
}


def exit_code(**overrides: str) -> int:
    environment = {"PATH": "/usr/bin:/bin", **TRUSTED, **overrides}
    return subprocess.run(["bash", str(GUARD)], env=environment, capture_output=True).returncode


def test_trusted_actor_passes() -> None:
    assert exit_code() == 0
    assert exit_code(IS_PULL_REQUEST="true", HEAD_REPOSITORY="netakalir/agent-room") == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"AGENTS_ENABLED": "false"},
        {"AGENTS_ENABLED": ""},
        {"ACTOR": "stranger"},
        {"ACTOR": "agent-room-builder"},
        {"ACTOR": "neta*"},
        {"ACTOR": ""},
        {"AGENT_ACTORS": ""},
        {"IS_PULL_REQUEST": "true", "HEAD_REPOSITORY": "stranger/agent-room"},
        {"IS_PULL_REQUEST": "true", "HEAD_REPOSITORY": ""},
    ],
)
def test_everything_else_is_blocked(overrides: dict[str, str]) -> None:
    assert exit_code(**overrides) != 0
