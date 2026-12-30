import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REVIEWERS = ("agent-room-bug-hunter[bot]", "agent-room-architect[bot]")
MAX_ROUNDS = 3
BRANCH = re.compile(r"^(?:feat|bugfix|chore)/(AR-\d+)-[a-z0-9-]+$")
REJECTED = "CHANGES_REQUESTED"

Record = dict[str, Any]


def login(record: Record) -> str:
    return (record.get("user") or {}).get("login", "")


def refusal(pull: Record, reviews: Sequence[Record], author: str, reviewed_sha: str) -> str | None:
    if login(pull) != author:
        return f"the pull request was not opened by {author}"
    if pull["state"] != "open":
        return "the pull request is not open"
    if (pull["head"].get("repo") or {}).get("full_name") != pull["base"]["repo"]["full_name"]:
        return "the pull request comes from a fork"
    if any(label["name"] == "needs-human" for label in pull["labels"]):
        return "the pull request is labeled needs-human"
    if not BRANCH.match(pull["head"]["ref"]):
        return "the branch name does not follow the convention"
    if reviewed_sha != pull["head"]["sha"]:
        return "the review is about an older commit"
    for reviewer in REVIEWERS:
        rejections = [r for r in reviews if login(r) == reviewer and r["state"] == REJECTED]
        if len(rejections) >= MAX_ROUNDS:
            return f"{reviewer} already rejected {MAX_ROUNDS} times"
    return None


def render(reviews: Sequence[Record], comments: Sequence[Record], head_sha: str) -> str:
    parts = ["# Review feedback to address"]
    for review in reviews:
        is_current = review.get("commit_id") == head_sha and review["state"] == REJECTED
        if login(review) in REVIEWERS and is_current:
            parts += [f"## {login(review)}", review.get("body") or ""]
    for comment in comments:
        if login(comment) in REVIEWERS and comment.get("commit_id") == head_sha:
            where = f"{comment.get('path')}:{comment.get('line')}"
            parts += [f"## {login(comment)} on {where}", comment.get("body") or ""]
    return "\n\n".join(parts) + "\n"


def flatten(path: Path) -> list[Record]:
    return [record for page in json.loads(path.read_text()) for record in page]


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pull", required=True, type=Path)
    parser.add_argument("--reviews", required=True, type=Path)
    parser.add_argument("--comments", required=True, type=Path)
    parser.add_argument("--author", required=True)
    parser.add_argument("--reviewed-sha", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    pull = json.loads(args.pull.read_text())
    reviews = flatten(args.reviews)
    reason = refusal(pull, reviews, args.author, args.reviewed_sha)
    if reason:
        print(f"skip: {reason}", file=sys.stderr)
        return 0
    args.output.write_text(render(reviews, flatten(args.comments), pull["head"]["sha"]))
    branch = pull["head"]["ref"]
    print(f"branch={branch}")
    print(f"key={BRANCH.match(branch)[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
