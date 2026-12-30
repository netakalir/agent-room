import base64
import json
import subprocess
from pathlib import Path

import pytest
from agent_scripts import load_script

tester = load_script("scripts/agents/tester.py")

BUILDER = "agent-room-builder[bot]"
REPOSITORY = "netakalir/agent-room"


def pull(**overrides) -> dict:
    head = {"ref": "feat/AR-7-x", "sha": "abc", "repo": {"full_name": REPOSITORY}}
    base = {"user": {"login": BUILDER}, "state": "open", "labels": [], "head": head}
    return base | overrides


def commit(login: str, committer: str = "web-flow", verified: bool = True) -> dict:
    return {
        "author": {"login": login},
        "committer": {"login": committer},
        "commit": {"verification": {"verified": verified}},
    }


@pytest.mark.parametrize(
    ("overrides", "commits", "verdict"),
    [
        ({}, [commit(BUILDER)], "test"),
        ({}, [commit(tester.TESTER), commit(BUILDER)], "test"),
        ({}, [commit(tester.TESTER, verified=False)], "test"),
        ({}, [commit(tester.TESTER)], "done"),
        ({"user": {"login": "netakalir"}}, [], "done"),
        ({"state": "closed"}, [], "done"),
        ({"labels": [{"name": "needs-human"}]}, [commit(tester.TESTER)], "blocked"),
        ({"head": {"ref": "main", "sha": "a", "repo": {"full_name": REPOSITORY}}}, [], "blocked"),
        ({"head": {"ref": "feat/AR-7-x", "sha": "a", "repo": None}}, [], "blocked"),
    ],
)
def test_selection(overrides: dict, commits: list, verdict: str) -> None:
    assert tester.select(pull(**overrides), commits, REPOSITORY).verdict == verdict


class Gh:
    def __init__(self, head: str = "abc") -> None:
        self.calls: list[tuple[str, ...]] = []
        self.head = head

    def __call__(self, *args: str) -> str:
        if args[-1] == ".head.sha":
            return self.head
        self.calls.append(args)
        return ""


def publish(tmp_path: Path, gh: Gh, packed: str, findings: str) -> None:
    tools = tester.pipeline.Tools(git=Gh(), gh=gh, jira=Gh())
    target = tester.pipeline.Target(
        role="tester", key="AR-7", repository="o/r", base="abc", pr_branch="feat/AR-7-x"
    )
    tester.publish(tools, target, packed, findings, "3", tmp_path, tmp_path)


def blank() -> str:
    fields = dict.fromkeys(("branch", "title", "body", "blocked", "bundle"), "")
    return base64.b64encode(json.dumps(fields).encode()).decode()


def test_no_new_tests_and_no_findings_is_a_success(tmp_path: Path) -> None:
    gh = Gh()
    publish(tmp_path, gh, blank(), "")
    assert gh.calls == []


def test_findings_label_the_pr_and_fail_the_run(tmp_path: Path) -> None:
    gh = Gh()
    with pytest.raises(tester.pipeline.PipelineError):
        publish(tmp_path, gh, blank(), "the source is wrong")
    assert "labels[]=needs-human" in gh.calls[0]
    assert gh.calls[1][:3] == ("pr", "comment", "3")


@pytest.mark.parametrize(
    ("raw", "allowed"),
    [
        (":000000 100644 0 a A\tbackend/tests/a.py", True),
        (":100644 000000 a 0 D\tbackend/tests/a.py", False),
        (":000000 120000 0 a A\tbackend/tests/link", False),
        (":100644 100755 a b M\tbackend/tests/run.py", False),
    ],
)
def test_only_regular_files_go_through_the_api(raw: str, allowed: bool) -> None:
    if allowed:
        tester.check_modes(lambda *args: raw, "abc")
    else:
        with pytest.raises(tester.pipeline.PipelineError):
            tester.check_modes(lambda *args: raw, "abc")


def test_real_commits_are_guarded_then_sent_to_the_api(tmp_path: Path, monkeypatch) -> None:
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(name, "a")
    for name in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "a@b.c")
    origin, agent, publisher = (tmp_path / name for name in ("origin", "agent", "publisher"))
    run = tester.pipeline.command("git", cwd=tmp_path)
    run("init", "--bare", "-b", "main", str(origin))
    run("clone", str(origin), str(agent))
    git = tester.pipeline.command("git", cwd=agent)
    git("commit", "--allow-empty", "-m", "base")
    git("push", "origin", "HEAD:main")
    run("clone", str(origin), str(publisher))
    base = git("rev-parse", "HEAD")
    git("switch", "-c", "feat/AR-7-x")
    (agent / "backend/tests").mkdir(parents=True)
    (agent / "backend/tests/test_a.py").write_text("x\n")
    git("add", "backend")
    git("commit", "-m", "test(api): add a")
    (agent / ".agent-output").mkdir()
    packed = tester.pipeline.pack(git, agent, base)
    gh = Gh(base)
    tools = tester.pipeline.Tools(
        git=tester.pipeline.command("git", cwd=publisher), gh=gh, jira=Gh()
    )
    target = tester.pipeline.Target(
        role="tester",
        key="AR-7",
        repository="o/r",
        base=base,
        pr_branch="feat/AR-7-x",
        remote=str(origin),
    )

    tester.publish(tools, target, packed, "", "3", publisher, tmp_path)

    assert gh.calls == [("api", "graphql", "--input", str(tmp_path / "commit.json"))]
    assert "backend/tests/test_a.py" in (tmp_path / "commit.json").read_text()


def test_a_run_on_an_outdated_head_changes_nothing(tmp_path: Path) -> None:
    gh = Gh(head="newer")
    publish(tmp_path, gh, blank(), "the source is wrong")
    assert gh.calls == []


@pytest.mark.parametrize(("head_after", "raises"), [("newer", False), ("abc", True)])
def test_a_rejected_commit_is_an_error_only_if_the_head_did_not_move(
    tmp_path: Path, monkeypatch, head_after: str, raises: bool
) -> None:
    gh = Gh()

    def reject(*args) -> None:
        gh.head = head_after
        raise subprocess.CalledProcessError(1, "gh", stderr="stale head")

    monkeypatch.setattr(tester, "commit_tests", reject)
    fields = dict.fromkeys(("branch", "title", "body", "blocked"), "") | {"bundle": "eA=="}
    packed = base64.b64encode(json.dumps(fields).encode()).decode()

    if raises:
        with pytest.raises(subprocess.CalledProcessError):
            publish(tmp_path, gh, packed, "")
    else:
        publish(tmp_path, gh, packed, "")
