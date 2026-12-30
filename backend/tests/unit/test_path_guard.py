import subprocess
from pathlib import Path

import pytest
from agent_scripts import REPO_ROOT, load_script

guard = load_script("scripts/agents/path_guard.py")

BUILDER = "agent-room-builder[bot]"
DESIGNER = "agent-room-designer[bot]"
TESTER = "agent-room-tester[bot]"
PLANNER = "agent-room-planner[bot]"


def commit(
    *paths: str, author: str = "someone", is_merge: bool = False, signed: bool = False
) -> "guard.Commit":
    email = f"1+{author}@users.noreply.github.com"
    return guard.Commit("a" * 40, author, email, is_merge, paths, signed)


def check(pr_author: str, *commits: "guard.Commit", changed_lines: int = 10) -> list[str]:
    return guard.violations(commits, pr_author, guard.DiffSize(changed_lines))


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
        "web/.claude/settings.json",
        "web/.mcp.json",
        "web/.npmrc",
        "web/pnpm-workspace.yaml",
        "web/.gitattributes",
        "backend/src/ruff.toml",
        "docs/GEMINI.md",
        "docs/.gemini/settings.json",
        "backend/tests/unit/test_path_guard.py",
    ],
)
def test_no_bot_may_change_protected_paths(path: str) -> None:
    for author in (BUILDER, DESIGNER, "dependabot[bot]"):
        assert check(author, commit(path, author=author))


def test_signed_tester_commit_on_builder_pr_is_judged_as_tester() -> None:
    tests = commit("backend/tests/unit/test_runs.py", author=TESTER, signed=True)
    assert check(BUILDER, tests) == []


@pytest.mark.parametrize("claimed_author", [TESTER, "netakalir"])
def test_commit_author_alone_does_not_escape_the_pr_author_rules(claimed_author: str) -> None:
    disguised = commit("backend/tests/unit/test_runs.py", author=claimed_author)
    assert check(BUILDER, disguised)


@pytest.mark.parametrize(
    "login", ["github-actions[bot]", "agent-room-typo[bot]", "builder[bot]", "claude[bot]"]
)
def test_unknown_bots_may_change_nothing(login: str) -> None:
    assert check(login, commit("docs/wiki/log.md", author=login))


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


def repo_with_branch(path: Path) -> Path:
    path.mkdir(exist_ok=True)
    run_git(path, "init", "--initial-branch=main")
    (path / ".github").mkdir()
    (path / ".github" / "ci.yml").write_text("name: ci\n")
    run_git(path, "add", "-A")
    run_git(path, "commit", "-m", "base")
    run_git(path, "switch", "-c", "work")
    (path / "docs").mkdir()
    return path


def commit_all(repo: Path) -> None:
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "work")


def test_moving_a_protected_file_is_caught_and_lockfiles_are_not_counted(tmp_path: Path) -> None:
    repo_with_branch(tmp_path)
    run_git(tmp_path, "mv", ".github/ci.yml", "docs/ci.yml")
    (tmp_path / "uv.lock").write_text("line\n" * 900)
    commit_all(tmp_path)

    commits = guard.read_commits(tmp_path, "main", "work")

    assert ".github/ci.yml" in commits[0].paths
    size = guard.diff_size(tmp_path, "main", "work")
    assert (size.changed_lines, size.protected) == (2, (".github/ci.yml", "uv.lock"))


def test_hiding_a_diff_with_gitattributes_is_caught(tmp_path: Path) -> None:
    repo_with_branch(tmp_path)
    (tmp_path / "docs" / ".gitattributes").write_text("* -diff\n")
    (tmp_path / "docs" / "big.md").write_text("line\n" * 900)
    commit_all(tmp_path)

    assert "docs/big.md" in guard.diff_size(tmp_path, "main", "work").unreadable


@pytest.mark.parametrize(("file", "status"), [("docs/a.md", 0), ("backend/a.py", 1)])
def test_exit_code_reflects_the_verdict(tmp_path: Path, file: str, status: int) -> None:
    repo_with_branch(tmp_path)
    (tmp_path / file).parent.mkdir(exist_ok=True)
    (tmp_path / file).write_text("x\n")
    commit_all(tmp_path)
    shared = ["--repo", str(tmp_path), "--base", "main", "--head", "work"]

    assert guard.main([*shared, "--author", PLANNER]) == status
    assert guard.main([*shared, "--role", "planner", "--size-base", "main"]) == status


def write_and_commit(repo: Path, branch: str, path: str) -> None:
    run_git(repo, "switch", branch)
    file = repo / path
    file.parent.mkdir(exist_ok=True)
    file.write_text("x\n")
    commit_all(repo)


def repo_behind_main(path: Path) -> Path:
    repo_with_branch(path)
    write_and_commit(path, "work", "docs/work.md")
    write_and_commit(path, "main", ".github/new.yml")
    run_git(path, "switch", "work")
    return path


def builder_verdict(repo: Path) -> list[str]:
    commits = guard.read_commits(repo, "main", "work")
    return guard.violations(commits, BUILDER, guard.diff_size(repo, "main", "work"))


def test_updating_a_branch_from_main_is_allowed(tmp_path: Path) -> None:
    repo_behind_main(tmp_path)
    run_git(tmp_path, "merge", "--no-ff", "-m", "update", "main")

    assert builder_verdict(tmp_path) == []


def test_a_merge_from_main_with_extra_changes_is_rejected(tmp_path: Path) -> None:
    repo_behind_main(tmp_path)
    run_git(tmp_path, "merge", "--no-ff", "--no-commit", "main")
    (tmp_path / ".github" / "ci.yml").write_text("name: changed\n")
    commit_all(tmp_path)

    assert builder_verdict(tmp_path)


def test_merging_a_branch_other_than_main_is_rejected(tmp_path: Path) -> None:
    repo_with_branch(tmp_path)
    run_git(tmp_path, "switch", "-c", "other")
    write_and_commit(tmp_path, "other", "docs/other.md")
    write_and_commit(tmp_path, "work", "docs/work.md")
    run_git(tmp_path, "merge", "--no-ff", "-m", "side", "other")

    assert builder_verdict(tmp_path)


def test_an_edit_carried_into_a_protected_path_by_a_merge_is_rejected(tmp_path: Path) -> None:
    repo_with_branch(tmp_path)
    source = tmp_path / "backend" / "src" / "x.py"
    source.parent.mkdir(parents=True)
    source.write_text("line\n" * 20)
    commit_all(tmp_path)
    run_git(tmp_path, "switch", "main")
    run_git(tmp_path, "merge", "--ff-only", "work")
    run_git(tmp_path, "switch", "work")
    source.write_text("line\n" * 20 + "agent\n")
    commit_all(tmp_path)
    run_git(tmp_path, "switch", "main")
    (tmp_path / "infra").mkdir()
    run_git(tmp_path, "mv", "backend/src/x.py", "infra/x.py")
    commit_all(tmp_path)
    run_git(tmp_path, "switch", "work")
    run_git(tmp_path, "merge", "--no-ff", "-m", "update", "main")

    assert builder_verdict(tmp_path) == ["infra/x.py: protected path, only the owner may change it"]


def test_a_hand_resolved_conflict_is_rejected(tmp_path: Path) -> None:
    repo_with_branch(tmp_path)
    write_and_commit(tmp_path, "work", "docs/same.md")
    run_git(tmp_path, "switch", "main")
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs" / "same.md").write_text("main\n")
    commit_all(tmp_path)
    run_git(tmp_path, "switch", "work")
    with pytest.raises(subprocess.CalledProcessError):
        run_git(tmp_path, "merge", "main")
    (tmp_path / "docs" / "same.md").write_text("resolved\n")
    commit_all(tmp_path)

    assert builder_verdict(tmp_path)


def test_an_octopus_merge_is_rejected(tmp_path: Path) -> None:
    repo_behind_main(tmp_path)
    run_git(tmp_path, "switch", "-c", "other", "work")
    write_and_commit(tmp_path, "other", "docs/other.md")
    run_git(tmp_path, "switch", "work")
    write_and_commit(tmp_path, "work", "docs/more.md")
    run_git(tmp_path, "merge", "--no-ff", "-m", "octopus", "main", "other")

    assert builder_verdict(tmp_path)


def test_signed_tester_shas_are_read_from_a_file(tmp_path: Path) -> None:
    repo = repo_with_branch(tmp_path / "repo")
    (repo / "backend" / "tests").mkdir(parents=True)
    (repo / "backend" / "tests" / "test_a.py").write_text("x\n")
    commit_all(repo)
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    shas = tmp_path / "shas"
    shas.write_text(head.stdout)
    shared = ["--repo", str(repo), "--base", "main", "--head", "work", "--author", BUILDER]

    assert guard.main(shared) == 1
    assert guard.main([*shared, "--tester-shas", str(shas)]) == 0


def test_codeowners_covers_every_protected_path() -> None:
    lines = (REPO_ROOT / "CODEOWNERS").read_text().splitlines()
    owned = {line.split()[0].lstrip("/") for line in lines if line.endswith(" @netakalir")}
    protected = (*guard.RED_PREFIXES, *guard.RED_FILES, *guard.RED_NAMES, *guard.LOCKFILE_NAMES)
    protected += tuple(f"{segment}/" for segment in guard.RED_SEGMENTS)
    assert set(protected) <= owned
