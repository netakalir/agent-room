import argparse
import base64
import importlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
pipeline = importlib.import_module("pipeline")
jira_script = importlib.import_module("jira")

MAX_ACTIONS = 30
MAX_PACKED_CHARS = 90_000
MAX_LOG_CHARS = 4_000
LABELS = (jira_script.AGENT_READY, jira_script.UI_LABEL)
ISSUE_TYPES = ("Task", "Bug")
LOG_PATH = "docs/wiki/log.md"
SUMMARY_LABEL = "agent-summary"
SUMMARY_TITLE = "Agent daily summary"

Action = dict[str, Any]


@dataclass(frozen=True)
class Spec:
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()


SPECS = {
    "set_summary": Spec(("key", "summary")),
    "append_description": Spec(("key", "markdown")),
    "comment": Spec(("key", "text")),
    "label": Spec(("key",), ("add", "remove")),
    "create": Spec(("type", "summary", "markdown"), ("parent", "add")),
    "create_sprint": Spec(("name",), ("goal",)),
    "start_sprint": Spec(("sprint", "start_date", "end_date")),
    "close_sprint": Spec(("sprint",)),
    "add_to_sprint": Spec(("sprint", "keys")),
}


def check_action(action: Any, project: str) -> None:
    spec = SPECS.get(action.get("op")) if isinstance(action, dict) else None
    if spec is None:
        raise pipeline.PipelineError("unknown action")
    fields = {name: value for name, value in action.items() if name != "op"}
    known = {*spec.required, *spec.optional}
    if not set(spec.required) <= set(fields) or not set(fields) <= known:
        raise pipeline.PipelineError(f"wrong fields for {action['op']}")
    for name, value in fields.items():
        check_field(name, value, project)


def check_field(name: str, value: Any, project: str) -> None:
    key_pattern = re.compile(rf"{re.escape(project)}-\d+")
    if name in ("add", "remove"):
        valid = isinstance(value, list) and all(label in LABELS for label in value)
    elif name == "keys":
        valid = isinstance(value, list) and all(
            isinstance(key, str) and key_pattern.fullmatch(key) for key in value
        )
    elif name in ("key", "parent"):
        valid = isinstance(value, str) and bool(key_pattern.fullmatch(value))
    elif name == "sprint":
        valid = type(value) is int
    elif name == "type":
        valid = value in ISSUE_TYPES
    else:
        valid = isinstance(value, str) and bool(value.strip())
    if not valid:
        raise pipeline.PipelineError(f"invalid {name}")


def perform(jira: Any, action: Action) -> str:
    match action["op"]:
        case "set_summary":
            jira.update(action["key"], action["summary"], None)
        case "append_description":
            jira.append_description(action["key"], action["markdown"])
        case "comment":
            jira.comment(action["key"], action["text"])
        case "label":
            jira.change_labels(action["key"], action.get("add", []), action.get("remove", []))
        case "create":
            key = jira.create(
                action["type"],
                action["summary"],
                action["markdown"],
                action.get("parent"),
                action.get("add", []),
            )
            return f"created {key}"
        case "create_sprint":
            return f"sprint: created {jira.create_sprint(action['name'], action.get('goal', ''))}"
        case "start_sprint":
            jira.set_sprint(
                action["sprint"],
                state="active",
                startDate=action["start_date"],
                endDate=action["end_date"],
            )
            return f"sprint: started {action['sprint']}"
        case "close_sprint":
            jira.set_sprint(action["sprint"], state="closed")
            return f"sprint: closed {action['sprint']}"
        case "add_to_sprint":
            jira.add_to_sprint(action["sprint"], action["keys"])
            return f"sprint: added {', '.join(action['keys'])} to {action['sprint']}"
    return f"{action['op']} {action['key']}"


def apply_actions(jira: Any, actions: Any, report: list[str]) -> None:
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        raise pipeline.PipelineError(f"expected a list of at most {MAX_ACTIONS} actions")
    for action in actions:
        check_action(action, jira.project)
    for action in actions:
        try:
            report.append(perform(jira, action))
        except jira_script.JiraError as error:
            report.append(f"failed: {action['op']}: {error}")
        except OSError as error:
            report.append(f"failed: {action['op']}: {error}, the rest was not attempted")
            return


def pack(workdir: Path) -> str:
    outbox = workdir / ".agent-output"
    actions = outbox / "actions.json"
    log = outbox / "log.md"
    result = {
        "actions": actions.read_text() if actions.is_file() else "[]",
        "log": log.read_text()[:MAX_LOG_CHARS] if log.is_file() else "",
    }
    packed = base64.b64encode(json.dumps(result, ensure_ascii=False).encode()).decode()
    if len(packed) > MAX_PACKED_CHARS:
        raise pipeline.PipelineError("the plan is too large to hand over")
    return packed


def unpack(packed: str) -> tuple[Any, str]:
    try:
        data = json.loads(base64.b64decode(packed, validate=True))
        return json.loads(data["actions"]), str(data["log"])[:MAX_LOG_CHARS]
    except (ValueError, KeyError, TypeError) as error:
        raise pipeline.PipelineError("the agent result is missing or malformed") from error


def open_log_pr(
    tools: pipeline.Tools, repository: str, remote: str, run_id: str, log: str, workdir: Path
) -> None:
    if not log.strip():
        return
    branch = f"chore/AR-51-planner-log-{run_id}"
    with (workdir / LOG_PATH).open("a") as stream:
        stream.write(f"\n{log.strip()}\n")
    tools.git("switch", "-c", branch)
    tools.git("add", LOG_PATH)
    message = "The planner records what it changed in Jira.\n\nRefs: AR-51"
    tools.git("commit", "-m", "docs(shared): add the planner log entry", "-m", message)
    pipeline.remote_git(tools.git, "push", remote, f"HEAD:refs/heads/{branch}")
    tools.gh(
        "pr",
        "create",
        "--repo",
        repository,
        "--base",
        "main",
        "--head",
        branch,
        "--title",
        "AR-51: planner log",
        "--body",
        f"Wiki log entry written by planner run {run_id}.",
    )


def section(title: str, lines: Sequence[str]) -> str:
    return "\n".join([f"### {title}", *([f"- {line}" for line in lines] or ["none"])])


def summary_body(
    day: str, merged: Sequence[str], report: Sequence[str], stuck: Sequence[str]
) -> str:
    sprint = [line for line in report if line.startswith("sprint:")]
    return "\n\n".join(
        [
            f"## {day}",
            section("PRs merged", merged),
            section("Sprint changes", sprint),
            section("Needs human", stuck),
            section("All planner changes", report),
        ]
    )


def needs_human(jira: Any) -> list[str]:
    query = f'project = "{jira.project}" AND labels = needs-human AND status != Done'
    try:
        issues = jira.search(query)
    except (jira_script.JiraError, OSError):
        return ["the list is unavailable, Jira did not answer"]
    return [f"{i['key']} {i['fields'].get('summary', '')}" for i in issues]


def publish_summary(
    tools: pipeline.Tools, jira: Any, repository: str, owner: str, report: Sequence[str]
) -> None:
    now = datetime.now(UTC)
    since = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    merged = tools.gh(
        "pr",
        "list",
        "--repo",
        repository,
        "--state",
        "merged",
        "--limit",
        "50",
        "--search",
        f"merged:>={since}",
        "--json",
        "number,title",
        "--jq",
        r'.[] | "#\(.number) \(.title)"',
    ).splitlines()
    stuck = needs_human(jira)
    body = summary_body(now.date().isoformat(), merged, report, stuck)
    description = "Daily summary of the agents"
    tools.gh(
        "label",
        "create",
        SUMMARY_LABEL,
        "--repo",
        repository,
        "--force",
        "--description",
        description,
    )
    issue = tools.gh(
        "issue",
        "list",
        "--repo",
        repository,
        "--label",
        SUMMARY_LABEL,
        "--state",
        "open",
        "--json",
        "number",
        "--jq",
        ".[0].number // empty",
    )
    if not issue:
        tools.gh(
            "issue",
            "create",
            "--repo",
            repository,
            "--title",
            SUMMARY_TITLE,
            "--label",
            SUMMARY_LABEL,
            "--assignee",
            owner,
            "--body",
            body,
        )
        return
    tools.gh("issue", "edit", issue, "--repo", repository, "--body", body)
    tools.gh("issue", "comment", issue, "--repo", repository, "--body", body)


def close_ticket(jira: Any, branch: str, base: str, default_branch: str, url: str) -> str:
    match = pipeline.BRANCH.match(branch)
    if base != default_branch:
        return f"merged into {base}, not {default_branch}"
    if not match:
        return "no ticket key in the branch name"
    key = match[1]
    if jira_script.NEEDS_HUMAN in jira.labels_of(key):
        return f"{key} needs a human, leaving it"
    jira.comment(key, f"Merged: {url}")
    jira.transition(key, "Done")
    return f"{key} moved to Done"


def snapshot(jira: Any) -> str:
    project = f'project = "{jira.project}"'
    queries = (
        f"{project} AND sprint in openSprints() ORDER BY rank",
        f"{project} AND status != Done AND (sprint is EMPTY OR sprint in futureSprints()) "
        "ORDER BY rank",
    )
    parts = ["# Sprints"]
    parts += [f"{s['id']}\t{s['state']}\t{s['name']}" for s in jira.sprints()]
    for title, query in zip(("# Open sprint", "# Backlog"), queries, strict=True):
        parts.append(title)
        parts += [jira_script.render_issue(issue) for issue in jira.search(query)]
    return "\n".join(parts) + "\n"


def jira_from(environment: Mapping[str, str]) -> Any:
    return jira_script.Jira(
        environment["JIRA_BASE_URL"],
        environment["JIRA_EMAIL"],
        environment["JIRA_API_TOKEN"],
        environment["JIRA_PROJECT"],
    )


def run_apply(environment: Mapping[str, str], workdir: Path) -> None:
    jira = jira_from(environment)
    tools = pipeline.real_tools(workdir)
    repository = environment["REPOSITORY"]
    report: list[str] = []
    try:
        actions, log = unpack(environment.get("RESULT", ""))
        apply_actions(jira, actions, report)
        remote = f"https://github.com/{repository}.git"
        open_log_pr(tools, repository, remote, environment["RUN_ID"], log, workdir)
    except pipeline.PipelineError as error:
        report.append(f"failed: {error}")
        raise
    finally:
        publish_summary(tools, jira, repository, environment["OWNER"], report)
    if any(line.startswith("failed:") for line in report):
        raise pipeline.PipelineError("some planner actions failed, see the daily summary")


def run_close(environment: Mapping[str, str]) -> None:
    print(
        close_ticket(
            jira_from(environment),
            environment["BRANCH"],
            environment["BASE_REF"],
            environment["DEFAULT_BRANCH"],
            environment["URL"],
        )
    )


def main(argv: Sequence[str], environment: Mapping[str, str]) -> int:
    parser = argparse.ArgumentParser(prog="planner.py")
    parser.add_argument("command", choices=["snapshot", "pack", "apply", "close"])
    command = parser.parse_args(argv).command
    workdir = Path.cwd()
    commands: dict[str, Callable[[], None]] = {
        "snapshot": lambda: print(snapshot(jira_from(environment))),
        "pack": lambda: print(pack(workdir)),
        "apply": lambda: run_apply(environment, workdir),
        "close": lambda: run_close(environment),
    }
    try:
        commands[command]()
    except (pipeline.PipelineError, jira_script.JiraError) as error:
        print(f"::error::planner: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"::error::planner: {' '.join(str(error.stderr).split())}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
