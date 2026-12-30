import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

NEEDS_HUMAN = "needs-human"
AGENT_READY = "agent-ready"
UI_LABEL = "ui"
PAGE_SIZE = 50
FIELDS = "summary,status,labels,assignee,issuetype,parent,description,comment"
TASK_LINE = re.compile(r"^[-*] \[([ xX])\] (.*)$")
BULLET_LINE = re.compile(r"^[-*] (.*)$")
HEADING_LINE = re.compile(r"^(#{1,6}) (.*)$")
INLINE_CODE = re.compile(r"(`[^`]+`)")

Send = Callable[[str, str, Mapping[str, str], bytes | None], bytes]
Node = dict[str, Any]


class JiraError(Exception):
    pass


def send_over_https(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> bytes:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:500]
        raise JiraError(f"{method} {url} returned {error.code}: {detail}") from error


def inline_nodes(text: str) -> list[Node]:
    nodes: list[Node] = []
    for part in filter(None, INLINE_CODE.split(text)):
        if len(part) > 2 and part.startswith("`") and part.endswith("`"):
            nodes.append({"type": "text", "text": part[1:-1], "marks": [{"type": "code"}]})
        else:
            nodes.append({"type": "text", "text": part})
    return nodes


def paragraph(text: str) -> Node:
    return {"type": "paragraph", "content": inline_nodes(text)}


def new_local_id() -> str:
    return str(uuid.uuid4())


def block_for(line: str) -> tuple[str, Node]:
    if match := TASK_LINE.match(line):
        state = "TODO" if match[1] == " " else "DONE"
        attrs = {"localId": new_local_id(), "state": state}
        return "taskList", {"type": "taskItem", "attrs": attrs, "content": inline_nodes(match[2])}
    if match := BULLET_LINE.match(line):
        return "bulletList", {"type": "listItem", "content": [paragraph(match[1])]}
    if match := HEADING_LINE.match(line):
        attrs = {"level": len(match[1])}
        return "block", {"type": "heading", "attrs": attrs, "content": inline_nodes(match[2])}
    return "block", paragraph(line)


def to_adf(markdown: str) -> Node:
    content: list[Node] = []
    open_list: Node | None = None
    for line in markdown.splitlines():
        if not line.strip():
            open_list = None
            continue
        kind, node = block_for(line.strip())
        if kind == "block":
            content.append(node)
            open_list = None
            continue
        if open_list is None or open_list["type"] != kind:
            open_list = {"type": kind, "content": []}
            if kind == "taskList":
                open_list["attrs"] = {"localId": new_local_id()}
            content.append(open_list)
        open_list["content"].append(node)
    return {"type": "doc", "version": 1, "content": content}


def to_text(node: Node | None) -> str:
    if not node:
        return ""
    kind = node.get("type")
    if kind == "text":
        is_code = any(mark.get("type") == "code" for mark in node.get("marks", []))
        return f"`{node['text']}`" if is_code else node["text"]
    if kind == "hardBreak":
        return "\n"
    inner = "".join(to_text(child) for child in node.get("content", []))
    if kind == "taskItem":
        box = "x" if node.get("attrs", {}).get("state") == "DONE" else " "
        return f"- [{box}] {inner}\n"
    if kind == "listItem":
        return f"- {inner.strip()}\n"
    if kind == "heading":
        return f"{'#' * node['attrs']['level']} {inner}\n"
    if kind == "paragraph":
        return f"{inner}\n"
    return inner


def render_issue(issue: Node) -> str:
    fields = issue["fields"]
    assignee = (fields.get("assignee") or {}).get("displayName", "unassigned")
    lines = [
        f"# {issue['key']}: {fields.get('summary', '')}",
        f"Status: {fields['status']['name']}",
        f"Labels: {', '.join(fields.get('labels', []))}",
        f"Assignee: {assignee}",
        "",
        to_text(fields.get("description")).strip(),
    ]
    for comment in (fields.get("comment") or {}).get("comments", []):
        author = comment.get("author", {}).get("displayName", "unknown")
        lines += ["", f"## Comment by {author}", to_text(comment.get("body")).strip()]
    return "\n".join(lines) + "\n"


class Jira:
    def __init__(
        self,
        base_url: str,
        email: str,
        token: str,
        project: str,
        send: Send = send_over_https,
    ) -> None:
        if not base_url.startswith("https://"):
            raise JiraError("JIRA_BASE_URL must start with https://")
        self.base_url = base_url.rstrip("/")
        self.project = project
        self.send = send
        credentials = base64.b64encode(f"{email}:{token}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {credentials}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def call(
        self,
        method: str,
        path: str,
        body: Node | None = None,
        query: Mapping[str, str] | None = None,
    ) -> Node:
        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"
        data = None if body is None else json.dumps(body).encode()
        response = self.send(method, url, self.headers, data)
        return json.loads(response) if response else {}

    def issue_path(self, key: str, suffix: str = "") -> str:
        if not re.fullmatch(rf"{re.escape(self.project)}-\d+", key):
            raise JiraError(f"'{key}' is not a ticket of project {self.project}")
        return f"/rest/api/3/issue/{key}{suffix}"

    def search(self, jql: str) -> list[Node]:
        issues: list[Node] = []
        seen_tokens: set[str] = set()
        query = {"jql": jql, "fields": FIELDS, "maxResults": str(PAGE_SIZE)}
        while True:
            page = self.call("GET", "/rest/api/3/search/jql", query=query)
            issues.extend(page.get("issues", []))
            token = page.get("nextPageToken")
            if not token or token in seen_tokens:
                return issues
            seen_tokens.add(token)
            query["nextPageToken"] = token

    def get(self, key: str) -> Node:
        return self.call("GET", self.issue_path(key), query={"fields": FIELDS})

    def labels_of(self, key: str) -> list[str]:
        return self.get(key)["fields"].get("labels", [])

    def ensure_agents_may_touch(self, key: str) -> None:
        if NEEDS_HUMAN in self.labels_of(key):
            raise JiraError(f"{key} is labeled {NEEDS_HUMAN}, agents must not change it")

    def assign_to_me(self, key: str) -> None:
        self.ensure_agents_may_touch(key)
        account = self.call("GET", "/rest/api/3/myself")["accountId"]
        self.call("PUT", self.issue_path(key, "/assignee"), {"accountId": account})

    def transition(self, key: str, status: str) -> None:
        self.ensure_agents_may_touch(key)
        path = self.issue_path(key, "/transitions")
        for transition in self.call("GET", path)["transitions"]:
            if transition["to"]["name"] == status:
                self.call("POST", path, {"transition": {"id": transition["id"]}})
                return
        raise JiraError(f"{key} has no transition to '{status}'")

    def comment(self, key: str, text: str) -> None:
        self.ensure_agents_may_touch(key)
        self.call("POST", self.issue_path(key, "/comment"), {"body": to_adf(text)})

    def change_labels(self, key: str, add: Sequence[str], remove: Sequence[str]) -> None:
        self.ensure_agents_may_touch(key)
        changes = [{"add": label} for label in add] + [{"remove": label} for label in remove]
        self.call("PUT", self.issue_path(key), {"update": {"labels": changes}})

    def start(self, key: str) -> None:
        self.assign_to_me(key)
        try:
            self.transition(key, "In Progress")
        except (JiraError, OSError):
            self.call("PUT", self.issue_path(key, "/assignee"), {"accountId": None})
            raise

    def claim(self, ui: bool, key: str | None = None) -> str | None:
        conditions = [
            f'project = "{self.project}"',
            "sprint in openSprints()",
            'status = "To Do"',
            "assignee is EMPTY",
            f'labels = "{AGENT_READY}"',
        ]
        if key:
            self.issue_path(key)
            conditions.append(f"key = {key}")
        for issue in self.search(f"{' AND '.join(conditions)} ORDER BY rank"):
            labels = issue["fields"].get("labels", [])
            if NEEDS_HUMAN not in labels and (UI_LABEL in labels) == ui:
                self.start(issue["key"])
                return issue["key"]
        return None

    def create(
        self,
        issue_type: str,
        summary: str,
        description: str,
        parent: str | None,
        labels: Sequence[str],
    ) -> str:
        fields: Node = {
            "project": {"key": self.project},
            "issuetype": {"name": issue_type},
            "summary": summary,
            "description": to_adf(description),
            "labels": list(labels),
        }
        if parent:
            self.issue_path(parent)
            fields["parent"] = {"key": parent}
        return self.call("POST", "/rest/api/3/issue", {"fields": fields})["key"]

    def update(self, key: str, summary: str | None, description: str | None) -> None:
        self.ensure_agents_may_touch(key)
        fields: Node = {}
        if summary:
            fields["summary"] = summary
        if description:
            fields["description"] = to_adf(description)
        if not fields:
            raise JiraError("nothing to update")
        self.call("PUT", self.issue_path(key), {"fields": fields})

    def append_description(self, key: str, markdown: str) -> None:
        current = self.get(key)["fields"].get("description")
        document = current or {"type": "doc", "version": 1, "content": []}
        self.ensure_agents_may_touch(key)
        document["content"] = [*document["content"], *to_adf(markdown)["content"]]
        self.call("PUT", self.issue_path(key), {"fields": {"description": document}})

    def board_id(self) -> int:
        query = {"projectKeyOrId": self.project}
        boards = self.call("GET", "/rest/agile/1.0/board", query=query)["values"]
        if not boards:
            raise JiraError(f"project {self.project} has no board")
        return boards[0]["id"]

    def sprints(self) -> list[Node]:
        path = f"/rest/agile/1.0/board/{self.board_id()}/sprint"
        return self.call("GET", path, query={"state": "active,future"})["values"]

    def create_sprint(self, name: str, goal: str) -> int:
        body = {"name": name, "goal": goal, "originBoardId": self.board_id()}
        return self.call("POST", "/rest/agile/1.0/sprint", body)["id"]

    def set_sprint(self, sprint_id: int, **changes: str) -> None:
        self.call("POST", f"/rest/agile/1.0/sprint/{sprint_id}", dict(changes))

    def add_to_sprint(self, sprint_id: int, keys: Sequence[str]) -> None:
        for key in keys:
            self.ensure_agents_may_touch(key)
        self.call("POST", f"/rest/agile/1.0/sprint/{sprint_id}/issue", {"issues": list(keys)})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jira.py")
    commands = parser.add_subparsers(dest="command", required=True)

    claim = commands.add_parser("claim")
    claim.add_argument("--ui", action="store_true")
    claim.add_argument("--key")
    commands.add_parser("show").add_argument("key")
    commands.add_parser("search").add_argument("jql")

    comment = commands.add_parser("comment")
    comment.add_argument("key")
    comment.add_argument("text")
    transition = commands.add_parser("transition")
    transition.add_argument("key")
    transition.add_argument("status", choices=["To Do", "In Progress", "In Review", "Done"])
    label = commands.add_parser("label")
    label.add_argument("key")
    label.add_argument("--add", action="append", default=[])
    label.add_argument("--remove", action="append", default=[])

    create = commands.add_parser("create")
    create.add_argument("--type", required=True, choices=["Epic", "Task", "Bug"])
    create.add_argument("--summary", required=True)
    create.add_argument("--description-file", required=True, type=Path)
    create.add_argument("--parent")
    create.add_argument("--label", action="append", default=[])
    update = commands.add_parser("update")
    update.add_argument("key")
    update.add_argument("--summary")
    update.add_argument("--description-file", type=Path)

    sprint = commands.add_parser("sprint").add_subparsers(dest="action", required=True)
    sprint.add_parser("list")
    new_sprint = sprint.add_parser("create")
    new_sprint.add_argument("name")
    new_sprint.add_argument("--goal", default="")
    start = sprint.add_parser("start")
    start.add_argument("id", type=int)
    start.add_argument("--start-date", required=True)
    start.add_argument("--end-date", required=True)
    sprint.add_parser("close").add_argument("id", type=int)
    add = sprint.add_parser("add")
    add.add_argument("id", type=int)
    add.add_argument("keys", nargs="+")
    return parser


def run_sprint(jira: Jira, args: argparse.Namespace) -> str:
    if args.action == "list":
        return "\n".join(f"{s['id']}\t{s['state']}\t{s['name']}" for s in jira.sprints())
    if args.action == "create":
        return str(jira.create_sprint(args.name, args.goal))
    if args.action == "start":
        jira.set_sprint(args.id, state="active", startDate=args.start_date, endDate=args.end_date)
    elif args.action == "close":
        jira.set_sprint(args.id, state="closed")
    else:
        jira.add_to_sprint(args.id, args.keys)
    return ""


def run(jira: Jira, args: argparse.Namespace) -> str:
    match args.command:
        case "claim":
            return jira.claim(args.ui, args.key) or ""
        case "show":
            return render_issue(jira.get(args.key))
        case "search":
            return "\n".join(
                f"{i['key']}\t{i['fields']['status']['name']}\t"
                f"{','.join(i['fields'].get('labels', []))}\t{i['fields'].get('summary', '')}"
                for i in jira.search(args.jql)
            )
        case "comment":
            jira.comment(args.key, args.text)
        case "transition":
            jira.transition(args.key, args.status)
        case "label":
            jira.change_labels(args.key, args.add, args.remove)
        case "create":
            description = args.description_file.read_text()
            return jira.create(args.type, args.summary, description, args.parent, args.label)
        case "update":
            file = args.description_file
            jira.update(args.key, args.summary, file.read_text() if file else None)
        case "sprint":
            return run_sprint(jira, args)
    return ""


def main(argv: Sequence[str], environment: Mapping[str, str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        jira = Jira(
            environment["JIRA_BASE_URL"],
            environment["JIRA_EMAIL"],
            environment["JIRA_API_TOKEN"],
            environment["JIRA_PROJECT"],
        )
        output = run(jira, args)
    except KeyError as error:
        print(f"jira: missing {error}", file=sys.stderr)
        return 1
    except (JiraError, OSError) as error:
        print(f"jira: {error}", file=sys.stderr)
        return 1
    if output:
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
