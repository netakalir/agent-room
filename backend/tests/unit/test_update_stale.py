import json
import subprocess

import pytest
from agent_scripts import load_script

stale = load_script("scripts/agents/update_stale.py")

BUILDER = "agent-room-builder[bot]"
ACTORS = f"netakalir, {BUILDER}"
REVIEWER = "agent-room-bug-hunter[bot]"


def review(state: str, commit: str = "sha1", author: str = REVIEWER) -> dict:
    return {"state": state, "commit_id": commit, "user": {"login": author}}


def pull(number: int, author: str = BUILDER, auto: bool = True, labels: tuple = ()) -> dict:
    return {
        "number": number,
        "user": {"login": author},
        "auto_merge": {"merge_method": "merge"} if auto else None,
        "head": {"sha": f"sha{number}"},
        "labels": [{"name": name} for name in labels],
    }


class Fake:
    def __init__(
        self,
        pulls: list,
        errors: dict | None = None,
        reviews: list | None = None,
        incoming: tuple = (),
    ) -> None:
        self.reviews = reviews or []
        self.incoming = incoming
        self.pulls = pulls
        self.errors = errors or {}
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        if args[-1].endswith("/reviews"):
            return json.dumps([self.reviews])
        if "/compare/" in args[-1]:
            return json.dumps({"files": [{"filename": name} for name in self.incoming]})
        if "--slurp" in args:
            return json.dumps([self.pulls])
        self.calls.append(args)
        for number, message in self.errors.items():
            if f"repos/o/r/pulls/{number}/update-branch" in args:
                raise subprocess.CalledProcessError(1, args, stderr=message)
        return ""

    def paths(self) -> list[str]:
        return [next(arg for arg in call if arg.startswith("repos/")) for call in self.calls]


def test_only_agent_pull_requests_with_auto_merge_are_updated() -> None:
    gh = Fake([pull(1), pull(2, author="netakalir"), pull(3, auto=False), pull(4, "other[bot]")])

    assert stale.update_all(gh, "o/r", ACTORS)

    assert gh.paths() == ["repos/o/r/pulls/1/update-branch"]
    assert "expected_head_sha=sha1" in gh.calls[0]


def test_a_conflict_is_labelled_and_commented_once() -> None:
    conflict = {1: "gh: merge conflict between base and head (HTTP 422)"}
    first = Fake([pull(1)], conflict)
    again = Fake([pull(1, labels=("merge-conflict",))], conflict)

    assert stale.update_all(first, "o/r", ACTORS)
    assert stale.update_all(again, "o/r", ACTORS)

    assert first.paths()[1:] == ["repos/o/r/issues/1/comments", "repos/o/r/issues/1/labels"]
    assert again.paths() == ["repos/o/r/pulls/1/update-branch"]


def test_the_label_is_removed_once_the_branch_updates() -> None:
    gh = Fake([pull(1, labels=("merge-conflict",))])

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.paths()[-1] == "repos/o/r/issues/1/labels/merge-conflict"


@pytest.mark.parametrize(
    ("state", "commit", "updated"),
    [
        ("CHANGES_REQUESTED", "sha1", False),
        ("CHANGES_REQUESTED", "older", True),
        ("APPROVED", "sha1", True),
    ],
)
def test_a_rejected_head_is_left_for_the_fix_round(state: str, commit: str, updated: bool) -> None:
    gh = Fake([pull(1)], reviews=[review(state, commit)])

    stale.update_all(gh, "o/r", ACTORS)

    assert bool(gh.calls) is updated


@pytest.mark.parametrize(
    "reviews",
    [
        [review("CHANGES_REQUESTED", author="outsider")],
        [review("CHANGES_REQUESTED"), review("APPROVED")],
    ],
)
def test_only_the_latest_verdict_of_a_reviewer_counts(reviews: list) -> None:
    gh = Fake([pull(1)], reviews=reviews)

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.paths() == ["repos/o/r/pulls/1/update-branch"]


def test_an_approval_does_not_withdraw_the_other_reviewers_rejection() -> None:
    approval = review("APPROVED", author="agent-room-architect[bot]")
    gh = Fake([pull(1)], reviews=[review("CHANGES_REQUESTED"), approval])

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.calls == []


@pytest.mark.parametrize(
    ("states", "updated"),
    [
        (("CHANGES_REQUESTED",), False),
        (("CHANGES_REQUESTED", "COMMENTED"), False),
        (("CHANGES_REQUESTED", "APPROVED"), True),
        (("DISMISSED",), True),
    ],
)
def test_the_owners_rejection_holds_across_commits(states: tuple, updated: bool) -> None:
    reviews = [review(state, "older", "o") for state in states]
    gh = Fake([pull(1)], reviews=reviews)

    stale.update_all(gh, "o/r", ACTORS)

    assert bool(gh.calls) is updated


@pytest.mark.parametrize(
    "message",
    [
        "gh: refusing to allow an app to update a workflow (HTTP 403)",
        "gh: Resource not accessible by integration (HTTP 403)",
    ],
)
def test_incoming_workflow_changes_are_left_for_the_owner(message: str) -> None:
    incoming = (".github/workflows/ci.yml",)
    first = Fake([pull(1)], {1: message}, incoming=incoming)
    again = Fake([pull(1, labels=("needs-manual-update",))], {1: message}, incoming=incoming)

    assert stale.update_all(first, "o/r", ACTORS)
    assert stale.update_all(again, "o/r", ACTORS)

    assert first.paths()[1:] == ["repos/o/r/issues/1/comments", "repos/o/r/issues/1/labels"]
    assert "labels[]=needs-manual-update" in first.calls[-1]
    assert again.paths() == ["repos/o/r/pulls/1/update-branch"]


def test_labels_are_removed_once_the_branch_is_already_current() -> None:
    current = {1: "gh: There are no new commits on the base branch. (HTTP 422)"}
    gh = Fake([pull(1, labels=("needs-manual-update",))], current)

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.paths()[-1] == "repos/o/r/issues/1/labels/needs-manual-update"


def test_a_comment_does_not_withdraw_a_rejection() -> None:
    gh = Fake([pull(1)], reviews=[review("CHANGES_REQUESTED"), review("COMMENTED")])

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.calls == []


def test_a_pull_request_waiting_for_a_human_is_not_updated() -> None:
    gh = Fake([pull(1, labels=("needs-human",))])

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.calls == []


@pytest.mark.parametrize(
    ("message", "succeeded"),
    [
        ("gh: There are no new commits on the base branch. (HTTP 422)", True),
        ("gh: expected head sha didn't match current head ref. (HTTP 422)", True),
        ("gh: Resource not accessible by integration (HTTP 403)", False),
    ],
)
def test_other_failures_are_not_conflicts(message: str, succeeded: bool) -> None:
    gh = Fake([pull(1), pull(2)], {1: message})

    assert stale.update_all(gh, "o/r", ACTORS) is succeeded

    assert gh.paths() == ["repos/o/r/pulls/1/update-branch", "repos/o/r/pulls/2/update-branch"]
