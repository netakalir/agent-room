import json
import subprocess

import pytest
from agent_scripts import load_script

sr = load_script(".github/reviewers/submit_review.py")


def make_finding(
    severity: str = "minor",
    file_path: str | None = "src/app.py",
    line: int | None = 10,
    title: str = "Small issue",
    detail: str = "Fix this detail.",
) -> dict:
    return {
        "severity": severity,
        "file": file_path,
        "line": line,
        "title": title,
        "detail": detail,
    }


def make_completed(
    returncode: int = 0, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["gh"], returncode=returncode, stdout=stdout, stderr=stderr
    )


def test_extract_json_object_raw() -> None:
    raw = json.dumps({"verdict": "APPROVED", "summary": "Clean.", "findings": []})
    assert sr.extract_json_object(raw) == {
        "verdict": "APPROVED",
        "summary": "Clean.",
        "findings": [],
    }


def test_extract_json_object_fenced() -> None:
    raw = (
        "Result:\n```json\n"
        + json.dumps({"verdict": "CHANGES_REQUESTED", "summary": "Fix.", "findings": []})
        + "\n```"
    )
    assert sr.extract_json_object(raw)["verdict"] == "CHANGES_REQUESTED"


def test_extract_json_object_embedded() -> None:
    raw = 'Leading text {"verdict": "APPROVED", "summary": "Ok.", "findings": []} trailing text'
    assert sr.extract_json_object(raw)["verdict"] == "APPROVED"


@pytest.mark.parametrize("raw", ["", "   ", "not json", "[1, 2, 3]"])
def test_extract_json_object_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        sr.extract_json_object(raw)


def test_validate_review_payload_accepts_valid() -> None:
    payload = {"verdict": "APPROVED", "summary": "  Looks good.  ", "findings": [make_finding()]}
    verdict, summary, findings = sr.validate_review_payload(payload)
    assert verdict == "APPROVED"
    assert summary == "Looks good."
    assert len(findings) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"verdict": "COMMENT", "summary": "Ok", "findings": []},
        {"verdict": "APPROVED", "summary": " ", "findings": []},
        {"verdict": "APPROVED", "summary": "Ok", "findings": "none"},
        {"verdict": "APPROVED", "summary": "Ok", "findings": ["bad"]},
        {"verdict": "APPROVED", "summary": "Ok", "findings": [make_finding(severity="critical")]},
        {"verdict": "APPROVED", "summary": "Ok", "findings": [make_finding(title="")]},
        {"verdict": "APPROVED", "summary": "Ok", "findings": [make_finding(detail=" ")]},
        {"verdict": "APPROVED", "summary": "Ok", "findings": [make_finding(file_path=123)]},
        {"verdict": "APPROVED", "summary": "Ok", "findings": [make_finding(line=True)]},
    ],
)
def test_validate_review_payload_rejects_invalid(payload: dict) -> None:
    with pytest.raises((ValueError, TypeError)):
        sr.validate_review_payload(payload)


def test_enforce_verdict_downgrades_on_major_or_blocker() -> None:
    assert sr.enforce_verdict("APPROVED", [make_finding(severity="minor")]) == ("APPROVED", False)
    assert sr.enforce_verdict("APPROVED", [make_finding(severity="major")]) == (
        "CHANGES_REQUESTED",
        True,
    )
    assert sr.enforce_verdict("APPROVED", [make_finding(severity="blocker")]) == (
        "CHANGES_REQUESTED",
        True,
    )
    assert sr.enforce_verdict("CHANGES_REQUESTED", [make_finding(severity="blocker")]) == (
        "CHANGES_REQUESTED",
        False,
    )


def test_format_review_body_includes_findings_and_override_note() -> None:
    body = sr.format_review_body(
        "bug-hunter",
        "CHANGES_REQUESTED",
        "Found one bug.",
        [make_finding(severity="major", file_path="a.py", line=3, title="Bug", detail="Fix it.")],
        overridden=True,
    )
    assert "## bug-hunter review: `CHANGES_REQUESTED`" in body
    assert "downgraded from `APPROVED`" in body
    assert "- **[major]** Bug (`a.py:3`)" in body


def test_format_review_body_without_findings() -> None:
    body = sr.format_review_body("architect", "APPROVED", "Clean.", [], overridden=False)
    assert "No findings." in body


def test_count_previous_rejections_filters_by_bot_and_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = [
        [
            {"user": {"login": "bug-hunter[bot]"}, "state": "CHANGES_REQUESTED"},
            {"user": {"login": "bug-hunter[bot]"}, "state": "APPROVED"},
            {"user": {"login": "architect[bot]"}, "state": "CHANGES_REQUESTED"},
        ],
        [
            {"user": {"login": "bug-hunter[bot]"}, "state": "CHANGES_REQUESTED"},
        ],
    ]
    monkeypatch.setattr(
        sr, "run_gh_api", lambda *_args, **_kwargs: make_completed(stdout=json.dumps(pages))
    )
    assert sr.count_previous_rejections("org/repo", "7", "bug-hunter") == 2


def test_post_review_maps_event_names(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], str | None]] = []

    def fake_gh(args: list[str], stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
        calls.append((args, stdin_data))
        return make_completed()

    monkeypatch.setattr(sr, "run_gh_api", fake_gh)
    sr.post_review("org/repo", "7", "deadbeef", "APPROVED", "Ok")
    sr.post_review("org/repo", "7", "deadbeef", "CHANGES_REQUESTED", "No")

    assert json.loads(calls[0][1] or "{}")["event"] == "APPROVE"
    assert json.loads(calls[1][1] or "{}")["event"] == "REQUEST_CHANGES"


def test_add_needs_human_label_posts_to_issues_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[tuple[list[str], str | None]] = []

    def fake_gh(args: list[str], stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
        captured.append((args, stdin_data))
        return make_completed()

    monkeypatch.setattr(sr, "run_gh_api", fake_gh)
    sr.add_needs_human_label("org/repo", "12")

    assert "/repos/org/repo/issues/12/labels" in captured[0][0]
    assert json.loads(captured[0][1] or "{}") == {"labels": ["needs-human"]}


def _set_env(monkeypatch: pytest.MonkeyPatch, raw_output: str) -> None:
    monkeypatch.setenv("REVIEW_RAW_OUTPUT", raw_output)
    monkeypatch.setenv("REVIEWER_NAME", "bug-hunter")
    monkeypatch.setenv("APP_SLUG", "bug-hunter")
    monkeypatch.setenv("PR_NUMBER", "12")
    monkeypatch.setenv("REPO", "org/repo")
    monkeypatch.setenv("HEAD_SHA", "deadbeef")


def test_main_approves_and_exits_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, json.dumps({"verdict": "APPROVED", "summary": "Good.", "findings": []}))
    posted: list[str] = []
    labeled: list[str] = []

    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_a: 0)
    monkeypatch.setattr(sr, "post_review", lambda _r, _p, _s, v, _b: posted.append(v))
    monkeypatch.setattr(sr, "add_needs_human_label", lambda *_a: labeled.append("needs-human"))

    assert sr.main() == 0
    assert posted == ["APPROVED"]
    assert labeled == []


def test_main_fails_on_parse_error_without_posting(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, "garbage")
    posted: list[str] = []
    monkeypatch.setattr(sr, "post_review", lambda *_a: posted.append("x"))

    assert sr.main() == 1
    assert posted == []


def test_main_adds_needs_human_only_on_third_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(
        monkeypatch, json.dumps({"verdict": "CHANGES_REQUESTED", "summary": "Fix.", "findings": []})
    )
    labeled: list[str] = []

    monkeypatch.setattr(sr, "post_review", lambda *_a: None)
    monkeypatch.setattr(sr, "add_needs_human_label", lambda *_a: labeled.append("needs-human"))

    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_a: 1)
    assert sr.main() == 1
    assert labeled == []

    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_a: 2)
    assert sr.main() == 1
    assert labeled == ["needs-human"]
