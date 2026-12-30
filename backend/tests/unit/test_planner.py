import json

import pytest
from agent_scripts import load_script

planner = load_script("scripts/agents/planner.py")


class FakeJira:
    project = "AR"

    def __init__(self, labels: tuple[str, ...] = ()) -> None:
        self.calls: list[tuple] = []
        self.labels = list(labels)

    def __getattr__(self, name: str):
        def record(*args, **kwargs):
            self.calls.append((name, *args))
            return "AR-9"

        return record

    def labels_of(self, key: str) -> list[str]:
        return self.labels

    def search(self, jql: str) -> list[dict]:
        return [{"key": "AR-3", "fields": {"summary": "stuck"}}]


@pytest.mark.parametrize(
    "action",
    [
        {"op": "delete", "key": "AR-1"},
        {"op": "comment", "key": "OTHER-1", "text": "x"},
        {"op": "label", "key": "AR-1", "remove": ["needs-human"]},
        {"op": "set_summary", "key": "AR-1"},
        {"op": "comment", "key": "AR-1", "text": "x", "extra": 1},
        {"op": "close_sprint", "sprint": "1"},
        {"op": "add_to_sprint", "sprint": 1, "keys": ["AR-1/../x"]},
        "comment",
    ],
)
def test_one_invalid_action_stops_all_of_them(action) -> None:
    jira = FakeJira()
    valid = {"op": "comment", "key": "AR-1", "text": "x"}

    with pytest.raises(planner.pipeline.PipelineError):
        planner.apply_actions(jira, [valid, action])

    assert jira.calls == []


def test_valid_actions_are_applied_and_reported() -> None:
    jira = FakeJira()
    actions = [
        {"op": "append_description", "key": "AR-1", "markdown": "- [ ] x"},
        {"op": "create", "type": "Task", "summary": "s", "markdown": "m"},
        {"op": "close_sprint", "sprint": 4},
    ]

    report = planner.apply_actions(jira, actions)

    assert report == ["append_description AR-1", "created AR-9", "sprint: closed 4"]


@pytest.mark.parametrize(
    ("branch", "base", "labels", "moved"),
    [
        ("feat/AR-7-x", "main", (), True),
        ("feat/AR-7-x", "chore/AR-48-x", (), False),
        ("main", "main", (), False),
        ("feat/AR-7-x", "main", ("needs-human",), False),
    ],
)
def test_close_ticket(branch: str, base: str, labels: tuple, moved: bool) -> None:
    jira = FakeJira(labels)
    planner.close_ticket(jira, branch, base, "main", "url")
    assert (("transition", "AR-7", "Done") in jira.calls) is moved


def test_the_plan_survives_the_hand_over(tmp_path) -> None:
    (tmp_path / ".agent-output").mkdir()
    (tmp_path / ".agent-output/actions.json").write_text(json.dumps([{"op": "x"}]))
    assert planner.unpack(planner.pack(tmp_path)) == ([{"op": "x"}], "")


@pytest.mark.parametrize("existing", ["", "12"])
def test_summary_issue_is_created_once_then_updated(existing: str) -> None:
    calls: list[tuple] = []

    def gh(*args: str) -> str:
        calls.append(args)
        return existing if args[:2] == ("issue", "list") else ""

    tools = planner.pipeline.Tools(git=gh, gh=gh, jira=gh)

    planner.publish_summary(tools, FakeJira(), "o/r", "owner", ["sprint: closed 4"])

    verbs = [call[1] for call in calls if call[0] == "issue"]
    assert verbs == (["list", "edit", "comment"] if existing else ["list", "create"])
    body = calls[-1][-1]
    assert "sprint: closed 4" in body
    assert "AR-3 stuck" in body
