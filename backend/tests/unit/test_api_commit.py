import base64
import subprocess
from pathlib import Path

from agent_scripts import load_script

api_commit = load_script("scripts/agents/api_commit.py")


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    command = ["git", "-C", str(repo), *identity, *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def test_local_commits_become_one_api_commit(tmp_path: Path) -> None:
    git(tmp_path, "init", "--initial-branch=main")
    (tmp_path / "old.py").write_text("old\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-m", "base")
    base = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "rm", "old.py")
    git(tmp_path, "commit", "-m", "test(api): drop old test", "-m", "why one\n\nRefs: AR-1")
    (tmp_path / "new.py").write_text("new\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-m", "test(api): add new test")

    payload = api_commit.request(tmp_path, "o/r", "feat/AR-1-x", base)["variables"]["input"]

    assert payload["expectedHeadOid"] == base
    assert payload["message"]["headline"] == "test(api): drop old test"
    assert "test(api): add new test" in payload["message"]["body"]
    assert payload["fileChanges"] == {
        "additions": [{"path": "new.py", "contents": base64.b64encode(b"new\n").decode()}],
        "deletions": [{"path": "old.py"}],
    }
