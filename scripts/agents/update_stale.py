import argparse
import importlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
pipeline = importlib.import_module("pipeline")
review_feedback = importlib.import_module("review_feedback")

CONFLICT_LABEL = "merge-conflict"
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")
CONFLICT_ERROR = "merge conflict"
CURRENT_ERRORS = ("no new commits on the base branch", "expected head sha")
CONFLICT_COMMENT = (
    "`main` could not be merged into this branch because of a merge conflict. "
    "`path-guard` accepts only an unmodified merge of `main` on an agent pull request, "
    "so either close it and requeue the ticket, or resolve it as the owner and bypass the check."
)

Record = dict[str, Any]


def agent_logins(actors: str) -> frozenset[str]:
    logins = (login.strip() for login in actors.split(","))
    return frozenset(login for login in logins if login.endswith("[bot]"))


def is_candidate(pull: Record, agents: frozenset[str]) -> bool:
    return bool(pull["auto_merge"]) and (pull.get("user") or {}).get("login") in agents


def open_pulls(gh: pipeline.Run, repository: str) -> list[Record]:
    path = f"repos/{repository}/pulls?state=open&base=main&per_page=100"
    pages = json.loads(gh("api", "--paginate", "--slurp", path))
    return [pull for page in pages for pull in page]


def is_labelled(pull: Record, name: str = CONFLICT_LABEL) -> bool:
    return any(label["name"] == name for label in pull["labels"])


def is_rejected(gh: pipeline.Run, repository: str, pull: Record) -> bool:
    path = f"repos/{repository}/pulls/{pull['number']}/reviews"
    pages = json.loads(gh("api", "--paginate", "--slurp", path))
    verdicts = {
        review["user"]["login"]: review["state"]
        for page in pages
        for review in page
        if (review.get("user") or {}).get("login") in review_feedback.REVIEWERS
        and review["commit_id"] == pull["head"]["sha"]
        and review["state"] in VERDICTS
    }
    return "CHANGES_REQUESTED" in verdicts.values()


def report_conflict(gh: pipeline.Run, repository: str, pull: Record) -> None:
    if is_labelled(pull):
        return
    issue = f"repos/{repository}/issues/{pull['number']}"
    gh("api", f"{issue}/comments", "-f", f"body={CONFLICT_COMMENT}")
    gh("api", f"{issue}/labels", "-f", f"labels[]={CONFLICT_LABEL}")


def update(gh: pipeline.Run, repository: str, pull: Record) -> None:
    number = pull["number"]
    if is_labelled(pull, pipeline.NEEDS_HUMAN) or is_rejected(gh, repository, pull):
        print(f"update-stale-prs: #{number} is waiting for a fix or a human")
        return
    path = f"repos/{repository}/pulls/{number}/update-branch"
    try:
        gh("api", "-X", "PUT", path, "-f", f"expected_head_sha={pull['head']['sha']}")
    except subprocess.CalledProcessError as error:
        message = error.stderr.lower()
        if CONFLICT_ERROR in message:
            report_conflict(gh, repository, pull)
        elif not any(known in message for known in CURRENT_ERRORS):
            raise
        print(f"update-stale-prs: #{number} not updated: {error.stderr}")
        return
    if is_labelled(pull):
        gh("api", "-X", "DELETE", f"repos/{repository}/issues/{number}/labels/{CONFLICT_LABEL}")
    print(f"update-stale-prs: #{number} updated")


def update_all(gh: pipeline.Run, repository: str, actors: str) -> bool:
    agents = agent_logins(actors)
    succeeded = True
    for pull in open_pulls(gh, repository):
        if not is_candidate(pull, agents):
            continue
        try:
            update(gh, repository, pull)
        except subprocess.CalledProcessError as error:
            print(f"::error::update-stale-prs: #{pull['number']}: {' '.join(error.stderr.split())}")
            succeeded = False
    return succeeded


def main(argv: Sequence[str], environment: Mapping[str, str]) -> int:
    parser = argparse.ArgumentParser(prog="update_stale.py")
    parser.add_argument("--repository", required=True)
    args = parser.parse_args(argv)
    gh = pipeline.command("gh")
    return 0 if update_all(gh, args.repository, environment.get("AGENT_ACTORS", "")) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
