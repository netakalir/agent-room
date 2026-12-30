import argparse
import base64
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BRANCH = re.compile(r"^(?:feat|bugfix|chore)/(AR-\d+)-[a-z0-9-]+$")
REQUIRED_CHECKS = ("lint", "test", "secrets", "path-guard", "bug-hunter", "architect", "tester")
MAX_PACKED_CHARS = 120_000
MAX_TEXT_CHARS = 20_000
NEEDS_HUMAN = "needs-human"

Run = Callable[..., str]


class PipelineError(Exception):
    pass


@dataclass(frozen=True)
class Tools:
    git: Run
    gh: Run
    jira: Run


@dataclass(frozen=True)
class Result:
    branch: str
    title: str
    body: str
    blocked: str
    bundle: bytes


@dataclass(frozen=True)
class Target:
    role: str
    key: str
    repository: str
    base: str
    pr_branch: str = ""
    remote: str = ""


def command(*prefix: str, cwd: Path | None = None) -> Run:
    def run(*args: str) -> str:
        completed = subprocess.run(
            [*prefix, *args], cwd=cwd, check=True, capture_output=True, text=True
        )
        return completed.stdout.strip()

    return run


def read_text(path: Path) -> str:
    return path.read_text()[:MAX_TEXT_CHARS] if path.is_file() else ""


def pack(git: Run, workdir: Path, base: str) -> str:
    outbox = workdir / ".agent-output"
    branch = git("branch", "--show-current")
    bundle = b""
    if branch and int(git("rev-list", "--count", f"{base}..{branch}")):
        bundle_file = outbox / "commits.bundle"
        git("bundle", "create", str(bundle_file), f"{base}..{branch}")
        bundle = bundle_file.read_bytes()
    result = {
        "branch": branch,
        "title": read_text(outbox / "pr-title.txt"),
        "body": read_text(outbox / "pr-body.md"),
        "blocked": read_text(outbox / "blocked.md"),
        "bundle": base64.b64encode(bundle).decode(),
    }
    packed = base64.b64encode(json.dumps(result, ensure_ascii=False).encode()).decode()
    if len(packed) > MAX_PACKED_CHARS:
        raise PipelineError("the changes are too large to hand over")
    return packed


def unpack(packed: str) -> Result:
    try:
        data: dict[str, Any] = json.loads(base64.b64decode(packed, validate=True))
        texts = {name: str(data[name]) for name in ("branch", "title", "body", "blocked")}
        return Result(**texts, bundle=base64.b64decode(data["bundle"], validate=True))
    except (ValueError, KeyError, TypeError) as error:
        raise PipelineError("the agent result is missing or malformed") from error


def check_result(result: Result, target: Target) -> None:
    if result.blocked:
        raise PipelineError(result.blocked)
    if target.pr_branch and result.branch != target.pr_branch:
        raise PipelineError("the agent left the pull request branch")
    match = BRANCH.match(result.branch)
    if not match or match[1] != target.key:
        raise PipelineError(f"bad branch name '{result.branch}'")
    if not result.bundle:
        raise PipelineError("the agent made no commits")
    titled = result.title.startswith(f"{target.key}: ") and result.body
    if not target.pr_branch and not titled:
        raise PipelineError(f"the PR needs a title starting with '{target.key}: ' and a body")


def remote_git(git: Run, *args: str) -> str:
    return git(
        "-c",
        "credential.helper=",
        "-c",
        "credential.helper=!gh auth git-credential",
        *args,
    )


def load_commits(git: Run, result: Result, target: Target, scratch: Path) -> str:
    bundle_file = scratch / "commits.bundle"
    bundle_file.write_bytes(result.bundle)
    remote_git(git, "fetch", target.remote, "main")
    main_sha = git("rev-parse", "FETCH_HEAD")
    git("fetch", str(bundle_file), f"refs/heads/{result.branch}")
    head = git("rev-parse", "FETCH_HEAD")
    try:
        git("merge-base", "--is-ancestor", target.base, head)
        git("checkout", "--detach", head)
    except subprocess.CalledProcessError as error:
        raise PipelineError(f"the commits are not built on {target.base}") from error
    return main_sha


def rebase_onto_latest(git: Run, target: Target, main_sha: str) -> str:
    latest = main_sha
    if target.pr_branch:
        remote_git(git, "fetch", target.remote, target.pr_branch)
        latest = git("rev-parse", "FETCH_HEAD")
    try:
        git("rebase", "--onto", latest, target.base)
    except subprocess.CalledProcessError as error:
        raise PipelineError(f"the commits do not apply on top of {latest}") from error
    return latest


def guard(target: Target, workdir: Path, base: str, main_sha: str) -> None:
    script = Path(__file__).with_name("path_guard.py")
    arguments = ["--repo", str(workdir), "--role", target.role, "--base", base, "--head", "HEAD"]
    completed = subprocess.run(
        [sys.executable, "-I", str(script), *arguments, "--size-base", main_sha],
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        raise PipelineError(f"path-guard rejected the changes:\n{completed.stdout}")


def required_checks(gh: Run, repository: str) -> set[str]:
    classic = gh(
        "api",
        f"repos/{repository}/branches/main",
        "--jq",
        ".protection.required_status_checks.contexts // [] | .[]",
    )
    rules = gh(
        "api",
        f"repos/{repository}/rules/branches/main",
        "--jq",
        '.[] | select(.type == "required_status_checks")'
        " | .parameters.required_status_checks[].context",
    )
    return {*classic.splitlines(), *rules.splitlines()}


def enable_auto_merge(gh: Run, repository: str, url: str) -> None:
    try:
        missing = [c for c in REQUIRED_CHECKS if c not in required_checks(gh, repository)]
        if missing:
            print(f"::warning::auto-merge not enabled, not required on main: {', '.join(missing)}")
            return
        gh("pr", "merge", url, "--auto", "--rebase")
    except subprocess.CalledProcessError as error:
        print(f"::warning::auto-merge not enabled: {error.stderr}")


def publish(tools: Tools, target: Target, packed: str, workdir: Path, scratch: Path) -> str:
    result = unpack(packed)
    check_result(result, target)
    main_sha = load_commits(tools.git, result, target, scratch)
    latest = rebase_onto_latest(tools.git, target, main_sha)
    guard(target, workdir, latest, main_sha)
    remote_git(tools.git, "push", target.remote, f"HEAD:refs/heads/{result.branch}")
    if target.pr_branch:
        tools.jira("comment", target.key, f"Pushed a fix for the review of {result.branch}.")
        return ""
    url = tools.gh(
        "pr",
        "create",
        "--repo",
        target.repository,
        "--base",
        "main",
        "--head",
        result.branch,
        "--title",
        result.title.splitlines()[0],
        "--body",
        result.body,
    )
    tools.jira("comment", target.key, f"Branch: {result.branch}\nPull request: {url}")
    tools.jira("transition", target.key, "In Review")
    enable_auto_merge(tools.gh, target.repository, url)
    return url


def attempt(action: Callable[[], str]) -> bool:
    try:
        action()
    except subprocess.CalledProcessError as error:
        print(f"::warning::{error.stderr}")
        return False
    return True


def handoff(tools: Tools, key: str, message: str, repository: str, pr: str) -> bool:
    actions: list[Callable[[], str]] = []
    if key:
        actions.append(lambda: tools.jira("comment", key, message))
        actions.append(lambda: tools.jira("label", key, "--add", NEEDS_HUMAN))
    if pr:
        labels = f"repos/{repository}/issues/{pr}/labels"
        actions.append(lambda: tools.gh("api", labels, "-f", f"labels[]={NEEDS_HUMAN}"))
        comments = f"repos/{repository}/issues/{pr}/comments"
        actions.append(lambda: tools.gh("api", comments, "-f", f"body={message}"))
    return all([attempt(action) for action in actions])


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pipeline.py")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pack").add_argument("--base", required=True)
    publishing = commands.add_parser("publish")
    for name in ("--role", "--key", "--repository", "--base"):
        publishing.add_argument(name, required=True)
    publishing.add_argument("--pr-branch", default="")
    handing = commands.add_parser("handoff")
    handing.add_argument("--repository", required=True)
    handing.add_argument("--message", required=True)
    handing.add_argument("--key", default="")
    handing.add_argument("--pr", default="")
    return parser.parse_args(argv)


def real_tools(workdir: Path) -> Tools:
    jira_script = str(Path(__file__).with_name("jira.py"))
    return Tools(
        git=command("git", "-c", "core.hooksPath=/dev/null", cwd=workdir),
        gh=command("gh", cwd=workdir),
        jira=command(sys.executable, "-I", jira_script, cwd=workdir),
    )


def main(argv: Sequence[str], environment: Mapping[str, str]) -> int:
    args = parse_args(argv)
    workdir = Path.cwd()
    tools = real_tools(workdir)
    try:
        if args.command == "pack":
            print(f"result={pack(tools.git, workdir, args.base)}")
        elif args.command == "handoff":
            done = handoff(tools, args.key, args.message, args.repository, args.pr)
            return 0 if done else 1
        else:
            target = Target(
                role=args.role,
                key=args.key,
                repository=args.repository,
                base=args.base,
                pr_branch=args.pr_branch,
                remote=f"https://github.com/{args.repository}.git",
            )
            scratch = Path(environment["RUNNER_TEMP"])
            publish(tools, target, environment.get("RESULT", ""), workdir, scratch)
    except PipelineError as error:
        print(f"::error::pipeline: {' '.join(str(error).split())}")
        if output := environment.get("GITHUB_OUTPUT"):
            with open(output, "a") as stream:
                stream.write(f"reason={' '.join(str(error).split())[:1000]}\n")
        return 1
    except subprocess.CalledProcessError as error:
        print(f"::error::pipeline: {error.stderr}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
