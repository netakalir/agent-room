import json
from pathlib import Path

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
        planner.apply_actions(jira, [valid, action], [])

    assert jira.calls == []


def test_valid_actions_are_applied_and_reported() -> None:
    jira = FakeJira()
    actions = [
        {"op": "append_description", "key": "AR-1", "markdown": "- [ ] x"},
        {"op": "create", "type": "Task", "summary": "s", "markdown": "m"},
        {"op": "close_sprint", "sprint": 4},
    ]

    report: list[str] = []
    planner.apply_actions(jira, actions, report)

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


class FlakyJira(FakeJira):
    def comment(self, key: str, text: str) -> None:
        if key == "AR-2":
            raise TimeoutError("slow")


def test_a_network_failure_keeps_the_report_of_what_already_happened() -> None:
    actions = [{"op": "comment", "key": key, "text": "x"} for key in ("AR-1", "AR-2", "AR-3")]
    report: list[str] = []

    planner.apply_actions(FlakyJira(), actions, report)

    assert report == ["comment AR-1", "failed: comment: slow, the rest was not attempted"]


def recorder(calls: list[tuple]):
    def run(*args: str) -> str:
        calls.append(args)
        return ""

    return run


def test_the_log_entry_is_appended_and_opened_as_a_pr(tmp_path: Path) -> None:
    (tmp_path / "docs/wiki").mkdir(parents=True)
    (tmp_path / planner.LOG_PATH).write_text("old\n")
    git, gh = [], []
    tools = planner.pipeline.Tools(git=recorder(git), gh=recorder(gh), jira=recorder([]))

    planner.open_log_pr(tools, "o/r", "remote", "42", "new entry", tmp_path)

    assert (tmp_path / planner.LOG_PATH).read_text() == "old\n\nnew entry\n"
    assert git[-1][-2:] == ("remote", "HEAD:refs/heads/chore/AR-51-planner-log-42")
    assert gh[0][:2] == ("pr", "create")


def test_an_empty_log_opens_nothing(tmp_path: Path) -> None:
    calls: list[tuple] = []
    run = recorder(calls)
    tools = planner.pipeline.Tools(git=run, gh=run, jira=run)

    planner.open_log_pr(tools, "o/r", "remote", "42", " ", tmp_path)

    assert calls == []


@pytest.mark.parametrize(
    ("actions", "fails"),
    [([{"op": "comment", "key": "AR-1", "text": "x"}], False), ([{"op": "nope"}], True)],
)
def test_apply_always_publishes_the_summary(
    monkeypatch, tmp_path: Path, actions: list, fails: bool
) -> None:
    gh: list[tuple] = []
    run = recorder(gh)
    tools = planner.pipeline.Tools(git=recorder([]), gh=run, jira=run)
    monkeypatch.setattr(planner, "jira_from", lambda environment: FakeJira())
    monkeypatch.setattr(planner.pipeline, "real_tools", lambda workdir: tools)
    (tmp_path / ".agent-output").mkdir()
    (tmp_path / ".agent-output/actions.json").write_text(json.dumps(actions))
    environment = {
        "REPOSITORY": "o/r",
        "OWNER": "owner",
        "RUN_ID": "1",
        "RESULT": planner.pack(tmp_path),
    }

    if fails:
        with pytest.raises(planner.pipeline.PipelineError):
            planner.run_apply(environment, tmp_path)
    else:
        planner.run_apply(environment, tmp_path)

    assert ("issue", "create") in [call[:2] for call in gh]


def test_the_snapshot_lists_sprints_and_both_queues() -> None:
    class SnapshotJira:
        project = "AR"

        def sprints(self) -> list[dict]:
            return [{"id": 1, "state": "active", "name": "S1"}]

        def search(self, jql: str) -> list[dict]:
            fields = {"summary": "t", "status": {"name": "To Do"}}
            key = "AR-1" if "openSprints" in jql and "EMPTY" not in jql else "AR-2"
            return [{"key": key, "fields": fields}]

    text = planner.snapshot(SnapshotJira())

    assert "1\tactive\tS1" in text
    assert text.index("# Open sprint") < text.index("AR-1") < text.index("# Backlog")
    assert "AR-2" in text.split("# Backlog")[1]


@pytest.mark.parametrize("error", [TimeoutError("slow"), planner.jira_script.JiraError("429")])
def test_the_summary_is_published_even_when_jira_stays_down(error: Exception) -> None:
    class DownJira(FakeJira):
        def search(self, jql: str) -> list[dict]:
            raise error

    calls: list[tuple] = []
    run = recorder(calls)
    tools = planner.pipeline.Tools(git=run, gh=run, jira=run)

    planner.publish_summary(tools, DownJira(), "o/r", "owner", ["comment AR-1"])

    assert "unavailable" in calls[-1][-1]
    assert "comment AR-1" in calls[-1][-1]
