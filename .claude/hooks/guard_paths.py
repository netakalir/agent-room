from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SCRATCH_PREFIX = ".agent-output/"

RED_PREFIXES = (
    ".github/",
    ".claude/",
    "scripts/agents/",
    "backend/src/agent_room/db/models/",
    "backend/src/agent_room/db/migrations/",
    "infra/",
)
RED_SEGMENTS = (".claude", ".gemini")
RED_FILES = (
    "CODEOWNERS",
    "backend/pyproject.toml",
    "backend/uv.lock",
    "backend/tests/unit/agent_scripts.py",
    "backend/tests/unit/test_agent_guard.py",
    "backend/tests/unit/test_path_guard.py",
    "backend/tests/unit/test_guard_paths.py",
)
RED_NAMES = (
    "CLAUDE.md",
    "CLAUDE.local.md",
    "AGENTS.md",
    "GEMINI.md",
    "package.json",
    ".mcp.json",
    ".gitattributes",
    ".npmrc",
    "pnpm-workspace.yaml",
    "pyproject.toml",
    "ruff.toml",
    ".ruff.toml",
)
LOCKFILE_NAMES = ("uv.lock", "pnpm-lock.yaml", "package-lock.json", "yarn.lock")


@dataclass(frozen=True)
class Role:
    allowed: tuple[str, ...]
    denied: tuple[str, ...] = ()


ROLES = {
    "builder": Role(allowed=("backend/src/", "docs/")),
    "designer": Role(allowed=("web/", "docs/"), denied=("web/tests/",)),
    "tester": Role(allowed=("backend/tests/", "web/tests/")),
    "planner": Role(allowed=("docs/",)),
    "bug-hunter": Role(allowed=()),
    "architect": Role(allowed=()),
}


def is_red(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = PurePosixPath(path).name
    return (
        any(segment in parts for segment in RED_SEGMENTS)
        or path.startswith(RED_PREFIXES)
        or path in RED_FILES
        or name in RED_NAMES
        or name in LOCKFILE_NAMES
    )


def is_allowed(path: str, role_name: str) -> bool:
    if path.startswith(SCRATCH_PREFIX):
        return True
    role = ROLES.get(role_name)
    if role is None or is_red(path):
        return False
    return path.startswith(role.allowed) and not path.startswith(role.denied)


def refusal(payload: str, environment: Mapping[str, str]) -> str | None:
    role_name = environment.get("AGENT_ROLE")
    if not role_name:
        return None
    try:
        event = json.loads(payload)
        tool_input = event["tool_input"]
        target = tool_input.get("file_path") or tool_input["notebook_path"]
        root = Path(environment.get("CLAUDE_PROJECT_DIR") or event["cwd"]).resolve()
        relative = (root / target).resolve().relative_to(root).as_posix()
    except (KeyError, TypeError, AttributeError, ValueError):
        return f"the {role_name} may only edit files inside the repository"
    if is_allowed(relative, role_name):
        return None
    return f"the {role_name} may not edit {relative}"


def main() -> int:
    reason = refusal(sys.stdin.read(), os.environ)
    if reason is None:
        return 0
    print(f"guard_paths: {reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
