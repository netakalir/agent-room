import json
from urllib.parse import parse_qs, urlparse

import pytest
from agent_scripts import load_script

jira_script = load_script("scripts/agents/jira.py")


def issue(key: str, *labels: str) -> dict:
    fields = {"summary": "title", "status": {"name": "To Do"}, "labels": list(labels)}
    return {"key": key, "fields": fields}


class FakeJira:
    def __init__(self, *issues: dict) -> None:
        self.issues = {item["key"]: item for item in issues}
        self.requests: list[tuple[str, str, dict | None]] = []
        self.queries: list[dict] = []

    def send(self, method, url, headers, body) -> bytes:
        parsed = urlparse(url)
        path = parsed.path
        self.requests.append((method, path, json.loads(body) if body else None))
        if path.endswith("/search/jql"):
            self.queries.append(parse_qs(parsed.query))
            return json.dumps({"issues": list(self.issues.values())}).encode()
        if path.endswith("/myself"):
            return b'{"accountId": "me"}'
        if path.endswith("/transitions") and method == "GET":
            return b'{"transitions": [{"id": "21", "to": {"name": "In Progress"}}]}'
        if method == "GET":
            return json.dumps(self.issues[path.rsplit("/", 1)[1]]).encode()
        return b""

    def writes(self) -> list[tuple[str, str, dict | None]]:
        return [request for request in self.requests if request[0] != "GET"]


def client(fake: FakeJira):
    return jira_script.Jira("https://example.atlassian.net", "a@b.c", "t", "AR", fake.send)


def test_claim_assigns_and_starts_the_first_matching_ticket() -> None:
    fake = FakeJira(
        issue("AR-1", "agent-ready", "ui"),
        issue("AR-2", "agent-ready", "needs-human"),
        issue("AR-3", "agent-ready"),
    )

    assert client(fake).claim(ui=False) == "AR-3"

    assert fake.writes() == [
        ("PUT", "/rest/api/3/issue/AR-3/assignee", {"accountId": "me"}),
        ("POST", "/rest/api/3/issue/AR-3/transitions", {"transition": {"id": "21"}}),
    ]
    jql = fake.queries[0]["jql"][0]
    for condition in ("openSprints()", 'status = "To Do"', "assignee is EMPTY", "agent-ready"):
        assert condition in jql


def test_claim_for_ui_takes_only_ui_tickets() -> None:
    fake = FakeJira(issue("AR-1", "agent-ready"), issue("AR-2", "agent-ready", "ui"))
    assert client(fake).claim(ui=True) == "AR-2"


def test_claim_with_nothing_ready_writes_nothing() -> None:
    fake = FakeJira()
    assert client(fake).claim(ui=False) is None
    assert fake.writes() == []


@pytest.mark.parametrize(
    "change",
    [
        lambda jira: jira.comment("AR-9", "hi"),
        lambda jira: jira.transition("AR-9", "Done"),
        lambda jira: jira.change_labels("AR-9", ["agent-ready"], []),
        lambda jira: jira.update("AR-9", "new", None),
        lambda jira: jira.assign_to_me("AR-9"),
        lambda jira: jira.add_to_sprint(1, ["AR-9"]),
    ],
)
def test_tickets_that_need_a_human_are_never_changed(change) -> None:
    fake = FakeJira(issue("AR-9", "needs-human"))
    with pytest.raises(jira_script.JiraError):
        change(client(fake))
    assert fake.writes() == []


@pytest.mark.parametrize("key", ["OTHER-1", "AR-1/../../x", "AR-1 OR 1=1"])
def test_keys_outside_the_project_are_rejected(key: str) -> None:
    with pytest.raises(jira_script.JiraError):
        client(FakeJira()).claim(ui=False, key=key)


def test_repeated_page_token_does_not_loop_forever() -> None:
    def send(method, url, headers, body) -> bytes:
        return b'{"issues": [{"key": "AR-1"}], "nextPageToken": "same"}'

    jira = jira_script.Jira("https://example.atlassian.net", "a@b.c", "t", "AR", send)
    assert len(jira.search("project = AR")) == 2


def test_plain_http_is_refused() -> None:
    with pytest.raises(jira_script.JiraError):
        jira_script.Jira("http://example.atlassian.net", "a@b.c", "t", "AR")


def test_markdown_survives_a_round_trip_with_checkboxes() -> None:
    markdown = "## Goal\nUse `uv` here\n- one\n- two\n\n- [ ] open\n- [x] done\n"
    document = jira_script.to_adf(markdown)

    assert [node["type"] for node in document["content"]] == [
        "heading",
        "paragraph",
        "bulletList",
        "taskList",
    ]
    assert jira_script.to_text(document).strip() == markdown.replace("\n\n", "\n").strip()


def test_a_failed_start_releases_the_ticket() -> None:
    fake = FakeJira(issue("AR-3", "agent-ready"))

    def send(method, url, headers, body) -> bytes:
        if url.endswith("/transitions") and method == "GET":
            fake.requests.append((method, url, None))
            return b'{"transitions": []}'
        return fake.send(method, url, headers, body)

    jira = jira_script.Jira("https://example.atlassian.net", "a@b.c", "t", "AR", send)
    with pytest.raises(jira_script.JiraError):
        jira.claim(ui=False)

    assert fake.writes()[-1] == ("PUT", "/rest/api/3/issue/AR-3/assignee", {"accountId": None})


def test_main_prints_the_claimed_key_and_reports_missing_settings(capsys, monkeypatch) -> None:
    fake = FakeJira(issue("AR-3", "agent-ready"))
    real = jira_script.Jira
    monkeypatch.setattr(jira_script, "Jira", lambda *args: real(*args, fake.send))
    environment = {
        "JIRA_BASE_URL": "https://example.atlassian.net",
        "JIRA_EMAIL": "a@b.c",
        "JIRA_API_TOKEN": "t",
        "JIRA_PROJECT": "AR",
    }

    assert jira_script.main(["claim"], environment) == 0
    assert capsys.readouterr().out == "AR-3\n"
    assert jira_script.main(["claim"], {}) == 1


def recording(responses: dict[str, bytes]):
    requests: list[tuple[str, str, dict | None]] = []

    def send(method, url, headers, body) -> bytes:
        path = urlparse(url).path
        requests.append((method, path, json.loads(body) if body else None))
        return responses.get(f"{method} {path}", b"")

    jira = jira_script.Jira("https://example.atlassian.net", "a@b.c", "t", "AR", send)
    return jira, requests


def run_command(jira, *argv: str) -> str:
    return jira_script.run(jira, jira_script.build_parser().parse_args(argv))


def test_create_and_update_send_adf_documents(tmp_path) -> None:
    description = tmp_path / "d.md"
    description.write_text("- [ ] done\n")
    jira, requests = recording(
        {
            "POST /rest/api/3/issue": b'{"key": "AR-5"}',
            "GET /rest/api/3/issue/AR-5": json.dumps(issue("AR-5")).encode(),
        }
    )
    options = ["--summary", "s", "--description-file", str(description)]

    assert run_command(jira, "create", "--type", "Task", *options, "--parent", "AR-1") == "AR-5"
    run_command(jira, "update", "AR-5", *options)

    created, updated = (request[2]["fields"] for request in requests if request[0] != "GET")
    assert created["parent"] == {"key": "AR-1"}
    assert updated["description"]["content"][0]["type"] == "taskList"


def test_sprint_commands_call_the_agile_api() -> None:
    jira, requests = recording(
        {
            "GET /rest/agile/1.0/board": b'{"values": [{"id": 7}]}',
            "GET /rest/agile/1.0/board/7/sprint": json.dumps(
                {"values": [{"id": 1, "state": "active", "name": "S1"}]}
            ).encode(),
            "POST /rest/agile/1.0/sprint": b'{"id": 2}',
            "GET /rest/api/3/issue/AR-1": json.dumps(issue("AR-1")).encode(),
        }
    )

    assert run_command(jira, "sprint", "list") == "1\tactive\tS1"
    assert run_command(jira, "sprint", "create", "S2") == "2"
    run_command(jira, "sprint", "start", "2", "--start-date", "a", "--end-date", "b")
    run_command(jira, "sprint", "close", "1")
    run_command(jira, "sprint", "add", "2", "AR-1")

    writes = [request for request in requests if request[0] == "POST"]
    assert [body.get("state") for _, _, body in writes[1:3]] == ["active", "closed"]
    assert writes[-1] == ("POST", "/rest/agile/1.0/sprint/2/issue", {"issues": ["AR-1"]})


def test_rendered_issue_includes_description_and_comments() -> None:
    ticket = issue("AR-1", "ui")
    ticket["fields"]["description"] = jira_script.to_adf("do this")
    comment = {"author": {"displayName": "N"}, "body": jira_script.to_adf("note")}
    ticket["fields"]["comment"] = {"comments": [comment]}

    text = jira_script.render_issue(ticket)

    assert "Labels: ui" in text
    assert "do this" in text
    assert "## Comment by N\nnote" in text


def test_appending_keeps_the_existing_description_nodes() -> None:
    link = {"type": "inlineCard", "attrs": {"url": "https://example.com"}}
    existing = {"type": "doc", "version": 1, "content": [link]}
    ticket = issue("AR-1")
    ticket["fields"]["description"] = existing
    fake = FakeJira(ticket)

    client(fake).append_description("AR-1", "more")

    content = fake.writes()[0][2]["fields"]["description"]["content"]
    assert content[0] == link
    assert len(content) == 2
