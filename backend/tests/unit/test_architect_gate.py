from pathlib import Path

import pytest
from agent_scripts import load_script

gate = load_script(".github/reviewers/architect_gate.py")


@pytest.mark.parametrize(
    ("bug_hunter", "scope", "required", "review", "expected_exit", "expected_submit"),
    [
        ("failure", "success", "true", "success", 1, False),
        ("skipped", "success", "false", "skipped", 1, False),
        ("success", "failure", "true", "success", 1, False),
        ("success", "cancelled", "true", "success", 1, False),
        ("success", "success", "false", "skipped", 0, False),
        ("success", "success", "true", "success", 0, True),
        ("success", "success", "true", "failure", 1, False),
        ("success", "success", "true", "skipped", 1, False),
        ("success", "success", "", "success", 1, False),
        ("success", "success", "maybe", "success", 1, False),
    ],
)
def test_decide_gate(
    bug_hunter: str,
    scope: str,
    required: str,
    review: str,
    expected_exit: int,
    expected_submit: bool,
) -> None:
    exit_code, submit, _message = gate.decide_gate(bug_hunter, scope, required, review)
    assert exit_code == expected_exit
    assert submit is expected_submit


def test_main_writes_submit_false_when_not_required(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "github_output"
    monkeypatch.setenv("BUG_HUNTER_RESULT", "success")
    monkeypatch.setenv("SCOPE_RESULT", "success")
    monkeypatch.setenv("SCOPE_REQUIRED", "false")
    monkeypatch.setenv("REVIEW_RESULT", "skipped")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    assert gate.main() == 0
    assert output.read_text(encoding="utf-8").strip() == "submit=false"


def test_main_writes_submit_true_when_required_and_review_succeeded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "github_output"
    monkeypatch.setenv("BUG_HUNTER_RESULT", "success")
    monkeypatch.setenv("SCOPE_RESULT", "success")
    monkeypatch.setenv("SCOPE_REQUIRED", "true")
    monkeypatch.setenv("REVIEW_RESULT", "success")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    assert gate.main() == 0
    assert output.read_text(encoding="utf-8").strip() == "submit=true"


def test_main_fails_without_writing_output_on_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "github_output"
    monkeypatch.setenv("BUG_HUNTER_RESULT", "success")
    monkeypatch.setenv("SCOPE_RESULT", "success")
    monkeypatch.setenv("SCOPE_REQUIRED", "invalid")
    monkeypatch.setenv("REVIEW_RESULT", "skipped")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    assert gate.main() == 1
    assert not output.exists()
    assert "::error::" in capsys.readouterr().err
