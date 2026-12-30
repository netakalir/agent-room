import argparse
import base64
import importlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
pipeline = importlib.import_module("pipeline")
api_commit = importlib.import_module("api_commit")

AGENT_AUTHOR = re.compile(r"^agent-room-(builder|designer)\[bot\]$")
TESTER = "agent-room-tester[bot]"
PLAIN_FILE_MODE = "100644"
DELETED_MODE = "000000"

Record = dict[str, Any]


@dataclass(frozen=True)
class Selection:
    verdict: str
    reason: str = ""
    key: str = ""
    branch: str = ""
    head: str = ""


def is_own_commit(commit: Record) -> bool:
    return (
        (commit.get("author") or {}).get("login") == TESTER
        and (commit.get("committer") or {}).get("login") == "web-flow"
        and commit["commit"]["verification"]["verified"]
    )


def select(pull: Record, commits: Sequence[Record], repository: str) -> Selection:
    if not AGENT_AUTHOR.match((pull.get("user") or {}).get("login", "")):
        return Selection("done", "not an agent pull request")
    if pull["state"] != "open":
        return Selection("done", "the pull request is not open")
    if (pull["head"].get("repo") or {}).get("full_name") != repository:
        return Selection("blocked", "the pull request comes from a fork")
    if any(label["name"] == pipeline.NEEDS_HUMAN for label in pull["labels"]):
        return Selection("blocked", "the pull request needs a human")
    branch = pipeline.BRANCH.match(pull["head"]["ref"])
    if not branch:
        return Selection("blocked", "unexpected branch name")
    if commits and is_own_commit(commits[-1]):
        return Selection("done", "the last commit is already mine")
    return Selection("test", "", branch[1], pull["head"]["ref"], pull["head"]["sha"])


def check_modes(git: pipeline.Run, base: str) -> None:
    for line in git("diff", "--raw", "--no-renames", base, "HEAD").splitlines():
        mode = line.split()[1]
        if mode == DELETED_MODE:
            raise pipeline.PipelineError(f"the tester may not delete tests: {line}")
        if mode != PLAIN_FILE_MODE:
            raise pipeline.PipelineError(f"only regular files can be committed: {line}")


def has_moved(tools: pipeline.Tools, target: pipeline.Target, pr: str) -> bool:
    path = f"repos/{target.repository}/pulls/{pr}"
    return tools.gh("api", path, "--jq", ".head.sha") != target.base


def publish(
    tools: pipeline.Tools,
    target: pipeline.Target,
    packed: str,
    findings: str,
    pr: str,
    workdir: Path,
    scratch: Path,
) -> None:
    result = pipeline.unpack(packed)
    if has_moved(tools, target, pr):
        print("tester: the pull request moved on, a newer run covers it")
        return
    if result.blocked:
        raise pipeline.PipelineError(result.blocked)
    if findings:
        labels = f"repos/{target.repository}/issues/{pr}/labels"
        tools.gh("api", labels, "-f", f"labels[]={pipeline.NEEDS_HUMAN}")
        tools.gh("pr", "comment", pr, "--repo", target.repository, "--body", findings)
    if result.bundle:
        try:
            commit_tests(tools, target, result, workdir, scratch)
        except subprocess.CalledProcessError:
            if not has_moved(tools, target, pr):
                raise
            print("tester: the pull request moved on, a newer run covers it")
            return
    if findings:
        raise pipeline.PipelineError("the tester found a problem in the source, see the comment")


def commit_tests(
    tools: pipeline.Tools,
    target: pipeline.Target,
    result: Any,
    workdir: Path,
    scratch: Path,
) -> None:
    if result.branch != target.pr_branch:
        raise pipeline.PipelineError("the agent left the pull request branch")
    main_sha = pipeline.load_commits(tools.git, result, target, scratch)
    pipeline.guard(target, workdir, target.base, main_sha)
    check_modes(tools.git, target.base)
    payload = api_commit.request(workdir, target.repository, target.pr_branch, target.base)
    request_file = scratch / "commit.json"
    request_file.write_text(json.dumps(payload))
    tools.gh("api", "graphql", "--input", str(request_file))


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="tester.py")
    commands = parser.add_subparsers(dest="command", required=True)
    selecting = commands.add_parser("select")
    for name in ("--pull", "--commits"):
        selecting.add_argument(name, required=True, type=Path)
    selecting.add_argument("--repository", required=True)
    publishing = commands.add_parser("publish")
    for name in ("--key", "--repository", "--base", "--pr-branch", "--pr"):
        publishing.add_argument(name, required=True)
    return parser.parse_args(argv)


def run_select(args: argparse.Namespace) -> None:
    pages = json.loads(args.commits.read_text())
    commits = [commit for page in pages for commit in page]
    selection = select(json.loads(args.pull.read_text()), commits, args.repository)
    if selection.reason:
        print(f"tester: {selection.reason}", file=sys.stderr)
    for name in ("verdict", "key", "branch", "head"):
        print(f"{name}={getattr(selection, name)}")


def main(argv: Sequence[str], environment: Mapping[str, str]) -> int:
    args = parse_args(argv)
    if args.command == "select":
        run_select(args)
        return 0
    workdir = Path.cwd()
    target = pipeline.Target(
        role="tester",
        key=args.key,
        repository=args.repository,
        base=args.base,
        pr_branch=args.pr_branch,
        remote=f"https://github.com/{args.repository}.git",
    )
    try:
        publish(
            pipeline.real_tools(workdir),
            target,
            environment.get("RESULT", ""),
            base64.b64decode(environment.get("FINDINGS", "")).decode(errors="replace"),
            args.pr,
            workdir,
            Path(environment["RUNNER_TEMP"]),
        )
    except pipeline.PipelineError as error:
        print(f"::error::tester: {' '.join(str(error).split())}")
        return 1
    except subprocess.CalledProcessError as error:
        print(f"::error::tester: {' '.join(str(error.stderr).split())}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
