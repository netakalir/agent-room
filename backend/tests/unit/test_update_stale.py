import json
import subprocess

import pytest
from agent_scripts import load_script

stale = load_script("scripts/agents/update_stale.py")

BUILDER = "agent-room-builder[bot]"
ACTORS = f"netakalir, {BUILDER}"


def pull(number: int, author: str = BUILDER, auto: bool = True, labels: tuple = ()) -> dict:
    return {
        "number": number,
        "user": {"login": author},
        "auto_merge": {"merge_method": "merge"} if auto else None,
        "head": {"sha": f"sha{number}"},
        "labels": [{"name": name} for name in labels],
    }


class Fake:
    def __init__(self, pulls: list, errors: dict | None = None) -> None:
        self.pulls = pulls
        self.errors = errors or {}
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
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

    assert first.paths()[1:] == ["repos/o/r/issues/1/labels", "repos/o/r/issues/1/comments"]
    assert again.paths() == ["repos/o/r/pulls/1/update-branch"]


def test_the_label_is_removed_once_the_branch_updates() -> None:
    gh = Fake([pull(1, labels=("merge-conflict",))])

    stale.update_all(gh, "o/r", ACTORS)

    assert gh.paths()[-1] == "repos/o/r/issues/1/labels/merge-conflict"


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
