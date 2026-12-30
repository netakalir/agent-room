import subprocess
from pathlib import Path

import pytest
from agent_scripts import REPO_ROOT, load_script

guard = load_script("scripts/agents/path_guard.py")

BUILDER = "agent-room-builder[bot]"
DESIGNER = "agent-room-designer[bot]"
TESTER = "agent-room-tester[bot]"
PLANNER = "agent-room-planner[bot]"


def commit(*paths: str, author: str = "someone", is_merge: bool = False):
    return guard.Commit("a" * 40, author, f"1+{author}@users.noreply.github.com", is_merge, paths)


def check(pr_author: str, *commits, changed_lines: int = 10) -> list[str]:
    return guard.violations(commits, pr_author, changed_lines)


@pytest.mark.parametrize(
    ("author", "path"),
    [
        (BUILDER, "backend/src/agent_room/services/runs.py"),
        (BUILDER, "docs/wiki/log.md"),
        (DESIGNER, "web/src/routes/+page.svelte"),
        (TESTER, "backend/tests/unit/test_runs.py"),
        (TESTER, "web/tests/home.spec.ts"),
        (PLANNER, "docs/wiki/log.md"),
    ],
)
def test_agent_may_change_its_own_paths(author: str, path: str) -> None:
    assert check(author, commit(path, author=author)) == []


@pytest.mark.parametrize(
    ("author", "path"),
    [
        (BUILDER, "backend/tests/unit/test_runs.py"),
        (BUILDER, "web/src/app.ts"),
        (DESIGNER, "web/tests/home.spec.ts"),
        (DESIGNER, "backend/src/agent_room/api/main.py"),
        (TESTER, "backend/src/agent_room/api/main.py"),
        (PLANNER, "backend/src/agent_room/api/main.py"),
        ("agent-room-architect[bot]", "docs/wiki/log.md"),
    ],
)
def test_agent_may_not_change_other_paths(author: str, path: str) -> None:
    assert check(author, commit(path, author=author))


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/reviewers.yml",
        ".github/reviewers/architect.md",
        ".claude/settings.json",
        "scripts/agents/path_guard.py",
        "CLAUDE.md",
        "docs/wiki/CLAUDE.md",
        "CODEOWNERS",
        "backend/src/agent_room/db/models/agent.py",
        "backend/src/agent_room/db/migrations/0001.py",
        "backend/pyproject.toml",
        "backend/uv.lock",
        "web/package.json",
        "web/pnpm-lock.yaml",
        "infra/compose.yaml",
    ],
)
def test_no_bot_may_change_protected_paths(path: str) -> None:
    for author in (BUILDER, DESIGNER, "dependabot[bot]"):
        assert check(author, commit(path, author=author))


def test_tester_commit_on_builder_pr_is_judged_as_tester() -> None:
    tests = commit("backend/tests/unit/test_runs.py", author=TESTER)
    assert check(BUILDER, tests) == []


def test_changing_commit_author_does_not_escape_the_pr_author_rules() -> None:
    disguised = commit("backend/tests/unit/test_runs.py", author="netakalir")
    assert check(BUILDER, disguised)


def test_human_pr_passes_and_bot_commits_on_it_are_still_checked() -> None:
    assert check("netakalir", commit(".github/workflows/ci.yml"), changed_lines=5000) == []
    assert check("netakalir", commit("backend/src/x.py", author=TESTER))


@pytest.mark.parametrize(("lines", "failures"), [(400, 0), (401, 1)])
def test_bot_diff_size_limit(lines: int, failures: int) -> None:
    assert len(check(BUILDER, changed_lines=lines)) == failures


def test_bot_pr_may_not_contain_merge_commits() -> None:
    assert check(BUILDER, commit(author=BUILDER, is_merge=True))


def run_git(repo: Path, *args: str) -> None:
    identity = ["-c", f"user.name={BUILDER}", "-c", "user.email=bot@example.invalid"]
    subprocess.run(["git", "-C", str(repo), *identity, *args], check=True, capture_output=True)


def test_moving_a_protected_file_is_caught_and_lockfiles_are_not_counted(tmp_path: Path) -> None:
    run_git(tmp_path, "init", "--initial-branch=main")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "ci.yml").write_text("name: ci\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "switch", "-c", "work")
    (tmp_path / "docs").mkdir()
    run_git(tmp_path, "mv", ".github/ci.yml", "docs/ci.yml")
    (tmp_path / "uv.lock").write_text("line\n" * 900)
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "move")

    commits = guard.read_commits(tmp_path, "main", "work")

    assert ".github/ci.yml" in commits[0].paths
    assert guard.count_changed_lines(tmp_path, "main", "work") == 2


def test_codeowners_covers_every_protected_path() -> None:
    lines = (REPO_ROOT / "CODEOWNERS").read_text().splitlines()
    owned = {line.split()[0].lstrip("/") for line in lines if line.endswith(" @netakalir")}
    protected = (*guard.RED_PREFIXES, *guard.RED_FILES, *guard.RED_NAMES, *guard.LOCKFILE_NAMES)
    assert set(protected) <= owned
