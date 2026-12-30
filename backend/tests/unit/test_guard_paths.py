import json
import subprocess
import sys
from pathlib import Path

import pytest
from agent_scripts import REPO_ROOT, load_script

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


@pytest.mark.parametrize(("role", "status"), [("builder", 2), ("", 0)])
def test_hook_process_blocks_with_exit_code_two(role: str, status: int) -> None:
    payload = json.dumps({"cwd": str(REPO_ROOT), "tool_input": {"file_path": "CLAUDE.md"}})
    command = [sys.executable, "-I", str(REPO_ROOT / ".claude/hooks/guard_paths.py")]
    environment = {"AGENT_ROLE": role}
    completed = subprocess.run(
        command, input=payload, env=environment, capture_output=True, text=True
    )
    assert completed.returncode == status


def test_hook_and_path_guard_share_the_same_policy() -> None:
    for name in ("RED_PREFIXES", "RED_SEGMENTS", "RED_FILES", "RED_NAMES", "LOCKFILE_NAMES"):
        assert getattr(hook, name) == getattr(guard, name)
    assert {name: (role.allowed, role.denied) for name, role in hook.ROLES.items()} == {
        name: (role.allowed, role.denied) for name, role in guard.ROLES.items()
    }


@pytest.mark.parametrize(
    "path",
    [
        "docs/GEMINI.md",
        "backend/src/.gemini/settings.json",
        "web/src/.claude/settings.json",
        "web/src/package.json",
        "backend/tests/unit/test_path_guard.py",
        "backend/src/agent_room/api/main.py",
        "docs/wiki/log.md",
    ],
)
def test_hook_and_path_guard_agree_on_protected_paths(path: str) -> None:
    assert hook.is_red(path) == guard.is_red(path)
