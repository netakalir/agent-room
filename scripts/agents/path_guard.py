import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_CHANGED_LINES = 400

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

BOT_PATTERN = re.compile(r"(?:^|\+)([\w-]+\[bot\])(?:@|$)")
AGENT_PREFIX = "agent-room-"


@dataclass(frozen=True)
class Commit:
    sha: str
    author_name: str
    author_email: str
    is_merge: bool
    paths: tuple[str, ...]
    is_signed_by_tester: bool = False
    is_clean_base_merge: bool = False


@dataclass(frozen=True)
class DiffSize:
    changed_lines: int
    unreadable: tuple[str, ...] = ()
    protected: tuple[str, ...] = ()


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


def is_bot(login: str) -> bool:
    return login.endswith("[bot]")


def role_of(login: str) -> str | None:
    role = login.removesuffix("[bot]").removeprefix(AGENT_PREFIX)
    return role if login == f"{AGENT_PREFIX}{role}[bot]" and role in ROLES else None


def bot_author(commit: Commit) -> str | None:
    for value in (commit.author_name, commit.author_email):
        if match := BOT_PATTERN.search(value):
            return match.group(1)
    return None


def path_violation(path: str, login: str) -> str | None:
    if is_red(path):
        return f"{path}: protected path, only the owner may change it"
    role_name = role_of(login)
    if role_name is None:
        return f"{path}: {login} is not a known agent"
    role = ROLES[role_name]
    if path.startswith(role.denied) or not path.startswith(role.allowed):
        return f"{path}: outside the paths of the {role_name}"
    return None


def judging_login(commit: Commit, pr_author: str) -> str | None:
    if not is_bot(pr_author):
        return bot_author(commit)
    if commit.is_signed_by_tester:
        return f"{AGENT_PREFIX}tester[bot]"
    return pr_author


def commit_violations(commit: Commit, login: str) -> list[str]:
    if commit.is_merge and not commit.is_clean_base_merge:
        return [f"{commit.sha[:8]}: only an unmodified merge of the base branch is allowed"]
    found = (path_violation(path, login) for path in commit.paths)
    return [f"{commit.sha[:8]} {violation}" for violation in found if violation]


def size_violations(size: DiffSize) -> list[str]:
    found = [f"{path}: binary diffs cannot be size checked" for path in size.unreadable]
    if size.changed_lines > MAX_CHANGED_LINES:
        found.append(
            f"diff has {size.changed_lines} changed lines, the limit is {MAX_CHANGED_LINES}"
        )
    return found


def violations(
    commits: Sequence[Commit], pr_author: str, size: DiffSize, forced_role: str | None = None
) -> list[str]:
    found: list[str] = []
    for commit in commits:
        login = (
            f"{AGENT_PREFIX}{forced_role}[bot]" if forced_role else judging_login(commit, pr_author)
        )
        if login:
            found.extend(commit_violations(commit, login))
    if forced_role or is_bot(pr_author):
        found.extend(size_violations(size))
        found.extend(
            f"{path}: protected path, only the owner may change it" for path in size.protected
        )
    return found


def git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    )
    return completed.stdout


def probe(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if completed.returncode > 1:
        completed.check_returncode()
    return completed


def is_clean_base_merge(repo: Path, sha: str, parents: Sequence[str], base: str) -> bool:
    if len(parents) != 2:
        return False
    ours, theirs = parents
    if probe(repo, "merge-base", "--is-ancestor", theirs, base).returncode:
        return False
    merged = probe(repo, "merge-tree", "--write-tree", ours, theirs)
    if merged.returncode:
        return False
    return git(repo, "rev-parse", f"{sha}^{{tree}}").strip() == merged.stdout.split()[0]


def read_commit(repo: Path, sha: str, base: str, tester_shas: frozenset[str]) -> Commit:
    header = git(repo, "show", "--no-patch", "--format=%an%x00%ae%x00%P", sha)
    name, email, parents = header.rstrip("\n").split("\0")
    changed = git(
        repo,
        "diff-tree",
        "-r",
        "--root",
        "--no-commit-id",
        "--no-renames",
        "--name-only",
        "-z",
        sha,
    )
    parent_shas = parents.split()
    return Commit(
        sha=sha,
        author_name=name,
        author_email=email,
        is_merge=len(parent_shas) > 1,
        paths=tuple(path for path in changed.split("\0") if path),
        is_signed_by_tester=sha in tester_shas,
        is_clean_base_merge=is_clean_base_merge(repo, sha, parent_shas, base),
    )


def read_commits(
    repo: Path, base: str, head: str, tester_shas: frozenset[str] = frozenset()
) -> list[Commit]:
    shas = git(repo, "rev-list", "--reverse", f"{base}..{head}").split()
    return [read_commit(repo, sha, base, tester_shas) for sha in shas]


def diff_size(repo: Path, base: str, head: str) -> DiffSize:
    output = git(repo, "diff", "--numstat", "--no-renames", "-z", f"{base}...{head}")
    total = 0
    unreadable: list[str] = []
    protected: list[str] = []
    for record in filter(None, output.split("\0")):
        added, deleted, path = record.split("\t", 2)
        if is_red(path):
            protected.append(path)
        if PurePosixPath(path).name in LOCKFILE_NAMES:
            continue
        if added == "-":
            unreadable.append(path)
        else:
            total += int(added) + int(deleted)
    return DiffSize(total, tuple(unreadable), tuple(protected))


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--size-base")
    parser.add_argument("--tester-shas", type=Path)
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--author", default="")
    who.add_argument("--role", choices=sorted(ROLES))
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    tester_shas = (
        frozenset(args.tester_shas.read_text().split()) if args.tester_shas else frozenset()
    )
    found = violations(
        read_commits(args.repo, args.base, args.head, tester_shas),
        pr_author=args.author,
        size=diff_size(args.repo, args.size_base or args.base, args.head),
        forced_role=args.role,
    )
    for violation in found:
        print(f"::error::path-guard: {violation}")
    if not found:
        print("path-guard: passed")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
