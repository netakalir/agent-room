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
REJECTED = "CHANGES_REQUESTED"
VERDICTS = ("APPROVED", REJECTED)
MANUAL_LABEL = "needs-manual-update"
CONFLICT_ERROR = "merge conflict"
CURRENT_ERROR = "no new commits on the base branch"
MOVED_ERROR = "expected head sha"
REFUSALS = ("http 403", "http 422")
WORKFLOWS = ".github/workflows/"
CONFLICT_COMMENT = (
    "`main` could not be merged into this branch because of a merge conflict. "
    "`path-guard` accepts only an unmodified merge of `main` on an agent pull request, "
    "so either close it and requeue the ticket, or resolve it as the owner and bypass the check."
)
MANUAL_COMMENT = (
    "`main` changed workflow files, and the app that updates branches may not push them. "
    "Click `Update branch` to bring this pull request up to date."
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


def latest_verdicts(reviews: Sequence[Record]) -> dict[str, str]:
    return {
        review_feedback.login(review): review["state"]
        for review in reviews
        if review["state"] in VERDICTS
    }


def is_rejected(gh: pipeline.Run, repository: str, pull: Record) -> bool:
    path = f"repos/{repository}/pulls/{pull['number']}/reviews"
    pages = json.loads(gh("api", "--paginate", "--slurp", path))
    reviews = [review for page in pages for review in page]
    owner = repository.split("/")[0]
    on_head = latest_verdicts([r for r in reviews if r["commit_id"] == pull["head"]["sha"]])
    return latest_verdicts(reviews).get(owner) == REJECTED or any(
        on_head.get(reviewer) == REJECTED for reviewer in review_feedback.REVIEWERS
    )


def report(gh: pipeline.Run, repository: str, pull: Record, label: str, comment: str) -> None:
    if is_labelled(pull, label):
        return
    issue = f"repos/{repository}/issues/{pull['number']}"
    gh("api", f"{issue}/comments", "-f", f"body={comment}")
    gh("api", f"{issue}/labels", "-f", f"labels[]={label}")


def clear_labels(gh: pipeline.Run, repository: str, pull: Record) -> None:
    labels = f"repos/{repository}/issues/{pull['number']}/labels"
    for label in (CONFLICT_LABEL, MANUAL_LABEL):
        if is_labelled(pull, label):
            gh("api", "-X", "DELETE", f"{labels}/{label}")


def brings_workflows(gh: pipeline.Run, repository: str, pull: Record) -> bool:
    comparison = json.loads(gh("api", f"repos/{repository}/compare/{pull['head']['sha']}...main"))
    return any(file["filename"].startswith(WORKFLOWS) for file in comparison["files"])


def is_workflow_refusal(gh: pipeline.Run, repository: str, pull: Record, message: str) -> bool:
    if "workflow" in message:
        return True
    refused = any(status in message for status in REFUSALS)
    return refused and brings_workflows(gh, repository, pull)


def handle_refusal(gh: pipeline.Run, repository: str, pull: Record, message: str) -> bool:
    if CONFLICT_ERROR in message:
        report(gh, repository, pull, CONFLICT_LABEL, CONFLICT_COMMENT)
    elif CURRENT_ERROR in message:
        clear_labels(gh, repository, pull)
    elif MOVED_ERROR not in message:
        if not is_workflow_refusal(gh, repository, pull, message):
            return False
        report(gh, repository, pull, MANUAL_LABEL, MANUAL_COMMENT)
    return True


def update(gh: pipeline.Run, repository: str, pull: Record) -> None:
    number = pull["number"]
    if is_labelled(pull, pipeline.NEEDS_HUMAN) or is_rejected(gh, repository, pull):
        print(f"update-stale-prs: #{number} is waiting for a fix or a human")
        return
    path = f"repos/{repository}/pulls/{number}/update-branch"
    try:
        gh("api", "-X", "PUT", path, "-f", f"expected_head_sha={pull['head']['sha']}")
    except subprocess.CalledProcessError as error:
        if not handle_refusal(gh, repository, pull, error.stderr.lower()):
            raise
        print(f"update-stale-prs: #{number} not updated: {error.stderr}")
        return
    clear_labels(gh, repository, pull)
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
