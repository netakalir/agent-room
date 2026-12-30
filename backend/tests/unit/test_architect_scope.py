from pathlib import Path

import pytest
from agent_scripts import load_script

scope = load_script(".github/reviewers/architect_scope.py")


@pytest.mark.parametrize(
    "paths",
    [
        ["README.md"],
        ["docs/guide.md"],
        ["docs/wiki/concepts/agent-team.md"],
        ["backend/tests/unit/test_a.py"],
        ["web/tests/e2e.spec.ts"],
        ["web/src/routes/+page.svelte"],
        ["docs/a.md", "backend/tests/unit/test_b.py", "web/src/lib/x.ts", "README.md"],
    ],
)
def test_safe_paths_do_not_require_architect(paths: list[str]) -> None:
    assert scope.is_architect_required(paths) is False


@pytest.mark.parametrize(
    "paths",
    [
        [],
        ["   ", ""],
        ["docs/wiki/decisions/0007-agent-team.md"],
        ["docs/wiki/CLAUDE.md"],
        ["backend/src/agent_room/api/main.py"],
        [".github/workflows/reviewers.yml"],
        ["CLAUDE.md"],
        ["unknown-top-level/file.txt"],
        ["docs/ok.md", "backend/src/agent_room/services/x.py"],
        ["docs/ok.md", "docs/wiki/decisions/0001-stack-choice.md"],
        ["/etc/passwd"],
        ["docs/../CLAUDE.md"],
        ["docs\\wiki\\decisions\\0001.md"],
    ],
)
def test_unsafe_mixed_unknown_or_empty_paths_require_architect(paths: list[str]) -> None:
    assert scope.is_architect_required(paths) is True


def test_rename_pairs_require_architect_when_either_side_is_unsafe() -> None:
    assert scope.is_architect_required(["backend/src/old.py", "docs/new.md"]) is True
    assert scope.is_architect_required(["docs/old.md", "backend/src/new.py"]) is True
    assert scope.is_architect_required(["docs/old.md", "docs/new.md"]) is False


def test_main_writes_github_output_from_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed = tmp_path / "changed.txt"
    changed.write_text("docs/a.md\nREADME.md\n", encoding="utf-8")
    output = tmp_path / "github_output"

    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr("sys.argv", ["architect_scope.py", str(changed)])

    assert scope.main() == 0
    assert output.read_text(encoding="utf-8").strip() == "required=false"


def test_main_requires_architect_for_empty_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed = tmp_path / "changed.txt"
    changed.write_text("", encoding="utf-8")
    output = tmp_path / "github_output"

    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr("sys.argv", ["architect_scope.py", str(changed)])

    assert scope.main() == 0
    assert output.read_text(encoding="utf-8").strip() == "required=true"
