import argparse
import base64
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

MUTATION = """mutation($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) { commit { oid } }
}"""


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def file_changes(repo: Path, base: str) -> dict[str, list[dict[str, str]]]:
    output = git(repo, "diff", "--name-status", "--no-renames", "-z", base, "HEAD").decode()
    fields = output.split("\0")[:-1]
    additions: list[dict[str, str]] = []
    deletions: list[dict[str, str]] = []
    for status, path in zip(fields[::2], fields[1::2], strict=True):
        if status == "D":
            deletions.append({"path": path})
        else:
            content = git(repo, "show", f"HEAD:{path}")
            additions.append({"path": path, "contents": base64.b64encode(content).decode()})
    return {"additions": additions, "deletions": deletions}


def commit_message(repo: Path, base: str) -> dict[str, str]:
    log = git(repo, "log", "--reverse", "-z", "--format=%B", f"{base}..HEAD").decode()
    messages = [message.strip() for message in log.split("\0") if message.strip()]
    headline, _, rest = messages[0].partition("\n")
    body = "\n\n".join(part for part in [rest.strip(), *messages[1:]] if part)
    return {"headline": headline, "body": body}


def request(repo: Path, repository: str, branch: str, base: str) -> dict:
    return {
        "query": MUTATION,
        "variables": {
            "input": {
                "branch": {"repositoryNameWithOwner": repository, "branchName": branch},
                "expectedHeadOid": base,
                "message": commit_message(repo, base),
                "fileChanges": file_changes(repo, base),
            }
        },
    }


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--base", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(request(args.repo, args.repository, args.branch, args.base)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
