import base64
import json
import subprocess
from pathlib import Path

import pytest
from agent_scripts import load_script

pipeline = load_script("scripts/agents/pipeline.py")

BRANCH = "feat/AR-7-add-runs"


def git(repo: Path, *args: str) -> str:
    return pipeline.command("git", "-C", str(repo))(*args)


def commit(repo: Path, path: str, text: str = "x\n") -> None:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    git(repo, "add", path)
    git(repo, "commit", "-m", path)


class Fake:
    def __init__(self, required: str = "", failing: str = "") -> None:
        self.calls: list[tuple[str, ...]] = []
        self.required = required
        self.failing = failing

    def __call__(self, *args: str) -> str:
        self.calls.append(args)
        if self.failing and self.failing in args:
            raise subprocess.CalledProcessError(1, args, stderr="boom")
        if args[:2] == ("pr", "create"):
            return "https://example/pr/1"
        if args[0] == "api" and args[1].endswith("/branches/main"):
            return self.required
        return ""


@pytest.fixture
def repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(name, "a")
    for name in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "a@b.c")
    origin, agent, publisher = (tmp_path / name for name in ("origin", "agent", "publisher"))
    git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", str(origin), str(agent))
    commit(agent, "README.md")
    git(agent, "push", "origin", "HEAD:main")
    git(tmp_path, "clone", str(origin), str(publisher))
    (agent / ".agent-output").mkdir()
    return origin, agent, publisher


def agent_result(agent: Path, path: str, title: str = "AR-7: add runs") -> tuple[str, str]:
    base = git(agent, "rev-parse", "HEAD")
    git(agent, "switch", "-c", BRANCH)
    commit(agent, path)
    (agent / ".agent-output/pr-title.txt").write_text(title)
    (agent / ".agent-output/pr-body.md").write_text("## What\n")
    return base, pipeline.pack(pipeline.command("git", cwd=agent), agent, base)


def publish(repos, tmp_path: Path, base: str, packed: str, gh: Fake, jira: Fake, **target):
    origin, _, publisher = repos
    tools = pipeline.Tools(git=pipeline.command("git", cwd=publisher), gh=gh, jira=jira)
    where = pipeline.Target(
        role="builder", key="AR-7", repository="o/r", base=base, remote=str(origin), **target
    )
    return pipeline.publish(tools, where, packed, publisher, tmp_path)


def test_publish_pushes_opens_the_pr_and_updates_jira(repos, tmp_path: Path) -> None:
    base, packed = agent_result(repos[1], "backend/src/a.py")
    gh, jira = Fake(), Fake()

    assert publish(repos, tmp_path, base, packed, gh, jira) == "https://example/pr/1"

    assert git(repos[0], "rev-parse", BRANCH) == git(repos[1], "rev-parse", "HEAD")
    assert jira.calls[-1] == ("transition", "AR-7", "In Review")
    assert not [call for call in gh.calls if call[:2] == ("pr", "merge")]


@pytest.mark.parametrize(
    ("path", "title"),
    [
        (".github/workflows/x.yml", "AR-7: add runs"),
        ("backend/tests/a.py", "AR-7: add runs"),
        ("backend/src/a.py", "wrong title"),
    ],
)
def test_publish_refuses_and_pushes_nothing(repos, tmp_path: Path, path: str, title: str) -> None:
    base, packed = agent_result(repos[1], path, title)
    gh = Fake()

    with pytest.raises(pipeline.PipelineError):
        publish(repos, tmp_path, base, packed, gh, Fake())

    assert git(repos[0], "branch", "--list", BRANCH) == ""
    assert gh.calls == []


def test_fix_round_pushes_to_the_existing_branch_without_a_new_pr(repos, tmp_path: Path) -> None:
    git(repos[1], "push", "origin", f"HEAD:{BRANCH}")
    base, packed = agent_result(repos[1], "backend/src/a.py")
    gh = Fake()

    publish(repos, tmp_path, base, packed, gh, Fake(), pr_branch=BRANCH)

    assert git(repos[0], "rev-parse", BRANCH) == git(repos[1], "rev-parse", "HEAD")
    assert gh.calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"branch": "main"},
        {"branch": "feat/AR-8-other"},
        {"blocked": "too big"},
        {"bundle": ""},
    ],
)
def test_tampered_or_blocked_results_are_refused(repos, tmp_path: Path, change: dict) -> None:
    base, packed = agent_result(repos[1], "backend/src/a.py")
    data = json.loads(base64.b64decode(packed)) | change
    tampered = base64.b64encode(json.dumps(data).encode()).decode()

    with pytest.raises(pipeline.PipelineError):
        publish(repos, tmp_path, base, tampered, Fake(), Fake())


@pytest.mark.parametrize("packed", ["", "not base64!", base64.b64encode(b"[]").decode()])
def test_a_missing_or_malformed_result_is_refused(packed: str) -> None:
    with pytest.raises(pipeline.PipelineError):
        pipeline.unpack(packed)


@pytest.mark.parametrize(
    ("required", "merged"),
    [
        ("\n".join(pipeline.REQUIRED_CHECKS), True),
        ("\n".join(pipeline.REQUIRED_CHECKS[:-1]), False),
        ("", False),
    ],
)
def test_auto_merge_needs_every_gate_to_be_required(required: str, merged: bool) -> None:
    gh = Fake(required)
    pipeline.enable_auto_merge(gh, "o/r", "url")
    assert (("pr", "merge", "url", "--auto", "--rebase") in gh.calls) is merged


def test_a_failing_auto_merge_does_not_fail_the_run() -> None:
    pipeline.enable_auto_merge(
        Fake("\n".join(pipeline.REQUIRED_CHECKS), failing="merge"), "o/r", "u"
    )


def test_handoff_tries_every_step_even_when_one_fails() -> None:
    gh, jira = Fake(), Fake(failing="comment")
    tools = pipeline.Tools(git=Fake(), gh=gh, jira=jira)

    assert pipeline.handoff(tools, "AR-7", "stopped", "o/r", "3") is False

    assert ("label", "AR-7", "--add", "needs-human") in jira.calls
    assert len(gh.calls) == 2


def test_fix_round_rebases_over_commits_pushed_meanwhile(repos, tmp_path: Path) -> None:
    origin, agent, _ = repos
    base = git(agent, "rev-parse", "HEAD")
    git(agent, "push", "origin", f"HEAD:{BRANCH}")
    _, packed = agent_result(agent, "backend/src/a.py")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-b", BRANCH, str(origin), str(other))
    commit(other, "backend/tests/test_a.py")
    git(other, "push", "origin", BRANCH)

    publish(repos, tmp_path, base, packed, Fake(), Fake(), pr_branch=BRANCH)

    files = git(origin, "ls-tree", "-r", "--name-only", BRANCH).split()
    assert {"backend/src/a.py", "backend/tests/test_a.py"} <= set(files)
