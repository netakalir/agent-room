import json
from pathlib import Path

import pytest
from agent_scripts import load_script

hook = load_script(".claude/hooks/guard_paths.py")
guard = load_script("scripts/agents/path_guard.py")


def refusal(tmp_path: Path, path: str, role: str | None) -> str | None:
    payload = json.dumps({"cwd": str(tmp_path), "tool_input": {"file_path": path}})
    environment = {"AGENT_ROLE": role} if role else {}
    return hook.refusal(payload, environment)


def test_no_role_leaves_the_owner_unaffected(tmp_path: Path) -> None:
    assert refusal(tmp_path, ".github/workflows/ci.yml", None) is None


@pytest.mark.parametrize(
    ("role", "path"),
    [
        ("builder", "backend/src/agent_room/api/main.py"),
        ("builder", ".agent-output/pr.md"),
        ("tester", "web/tests/home.spec.ts"),
    ],
)
def test_allowed_edit(tmp_path: Path, role: str, path: str) -> None:
    assert refusal(tmp_path, str(tmp_path / path), role) is None


@pytest.mark.parametrize(
    ("role", "path"),
    [
        ("builder", "backend/tests/unit/test_x.py"),
        ("builder", "backend/src/../tests/unit/test_x.py"),
        ("builder", "../outside.py"),
        ("builder", "/etc/passwd"),
        ("designer", "web/package.json"),
        ("unknown", "docs/wiki/log.md"),
    ],
)
def test_blocked_edit(tmp_path: Path, role: str, path: str) -> None:
    assert refusal(tmp_path, path, role)


def test_malformed_input_is_blocked_for_agents(tmp_path: Path) -> None:
    assert hook.refusal("not json", {"AGENT_ROLE": "builder"})


def test_hook_and_path_guard_share_the_same_policy() -> None:
    for name in ("RED_PREFIXES", "RED_FILES", "RED_NAMES", "LOCKFILE_NAMES"):
        assert getattr(hook, name) == getattr(guard, name)
    assert {name: (role.allowed, role.denied) for name, role in hook.ROLES.items()} == {
        name: (role.allowed, role.denied) for name, role in guard.ROLES.items()
    }
