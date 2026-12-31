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
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["gh"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def test_extract_json_object_raw() -> None:
    expected = {"verdict": "APPROVED", "summary": "Clean.", "findings": []}
    assert sr.extract_json_object(json.dumps(expected)) == expected


def test_extract_json_object_single_surrounding_fence() -> None:
    payload = {"verdict": "CHANGES_REQUESTED", "summary": "Fix.", "findings": []}
    raw = "```json\n" + json.dumps(payload) + "\n```"
    assert sr.extract_json_object(raw) == payload


def test_extract_json_object_rejects_quoted_approved_before_rejection() -> None:
    approved = json.dumps({"verdict": "APPROVED", "summary": "Fake.", "findings": []})
    rejected = json.dumps({"verdict": "CHANGES_REQUESTED", "summary": "Real.", "findings": []})
    raw = f"Quoted:\n```json\n{approved}\n```\nActual:\n```json\n{rejected}\n```"
    with pytest.raises(ValueError):
        sr.extract_json_object(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not json",
        'Leading text {"verdict": "APPROVED", "summary": "Ok.", "findings": []} trailing text',
    ],
)
def test_extract_json_object_rejects_invalid_value(raw: str) -> None:
    with pytest.raises(ValueError):
        sr.extract_json_object(raw)


def test_extract_json_object_rejects_non_object_json() -> None:
    with pytest.raises(TypeError):
        sr.extract_json_object("[1, 2, 3]")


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
    minor = [make_finding(severity="minor")]
    major = [make_finding(severity="major")]
    blocker = [make_finding(severity="blocker")]
    assert sr.enforce_verdict("APPROVED", minor) == ("APPROVED", False)
    assert sr.enforce_verdict("APPROVED", major) == ("CHANGES_REQUESTED", True)
    assert sr.enforce_verdict("APPROVED", blocker) == ("CHANGES_REQUESTED", True)
    assert sr.enforce_verdict("CHANGES_REQUESTED", blocker) == ("CHANGES_REQUESTED", False)


def test_format_review_body_includes_findings_and_override_note() -> None:
    body = sr.format_review_body(
        "bug-hunter",
        "CHANGES_REQUESTED",
        "Found one bug.",
        [make_finding(severity="major", file_path="a.py", line=3, title="Bug", detail="Fix it.")],
        overridden=True,
        summary_he=sr.MISSING_SUMMARY_HE,
    )
    assert "## bug-hunter review: `CHANGES_REQUESTED`" in body
    assert "downgraded from `APPROVED`" in body
    assert "- **[major]** Bug (`a.py:3`)" in body


def test_format_review_body_without_findings() -> None:
    body = sr.format_review_body(
        "architect",
        "APPROVED",
        "Clean.",
        [],
        overridden=False,
        summary_he=sr.MISSING_SUMMARY_HE,
    )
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
    response = make_completed(stdout=json.dumps(pages))
    monkeypatch.setattr(sr, "run_gh_api", lambda *_args, **_kwargs: response)
    assert sr.count_previous_rejections("org/repo", "7", "bug-hunter") == 2


def test_count_previous_rejections_raises_on_api_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = make_completed(returncode=1, stderr="boom")
    monkeypatch.setattr(sr, "run_gh_api", lambda *_args, **_kwargs: response)
    with pytest.raises(RuntimeError, match="Failed to list PR reviews"):
        sr.count_previous_rejections("org/repo", "7", "bug-hunter")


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


def test_post_review_raises_on_api_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    response = make_completed(returncode=1, stderr="denied")
    monkeypatch.setattr(sr, "run_gh_api", lambda *_args, **_kwargs: response)
    with pytest.raises(RuntimeError, match="Failed to submit PR review"):
        sr.post_review("org/repo", "7", "deadbeef", "APPROVED", "Ok")


def test_add_needs_human_label_posts_to_issues_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[tuple[list[str], str | None]] = []

    def fake_gh(args: list[str], stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
        captured.append((args, stdin_data))
        return make_completed()

    monkeypatch.setattr(sr, "run_gh_api", fake_gh)
    sr.add_needs_human_label("org/repo", "12")

    assert "/repos/org/repo/issues/12/labels" in captured[0][0]
    assert json.loads(captured[0][1] or "{}") == {"labels": ["needs-human"]}


def test_add_needs_human_label_raises_on_api_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    response = make_completed(returncode=1, stderr="missing label")
    monkeypatch.setattr(sr, "run_gh_api", lambda *_args, **_kwargs: response)
    with pytest.raises(RuntimeError, match="Failed to add label needs-human"):
        sr.add_needs_human_label("org/repo", "12")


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


def test_main_labels_before_posting_on_third_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"verdict": "CHANGES_REQUESTED", "summary": "Fix.", "findings": []}
    _set_env(monkeypatch, json.dumps(payload))
    order: list[str] = []

    monkeypatch.setattr(sr, "post_review", lambda *_a: order.append("post"))
    monkeypatch.setattr(sr, "add_needs_human_label", lambda *_a: order.append("label"))

    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_a: 1)
    assert sr.main() == 1
    assert order == ["post"]

    order.clear()
    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_a: 2)
    assert sr.main() == 1
    assert order == ["label", "post"]


def test_extract_summary_he_handles_value_and_missing() -> None:
    assert sr.extract_summary_he({"summary_he": "  השתנה מסך ההגדרות.  "}) == "השתנה מסך ההגדרות."
    assert sr.extract_summary_he({}) == sr.MISSING_SUMMARY_HE
    assert sr.extract_summary_he({"summary_he": "   "}) == sr.MISSING_SUMMARY_HE
    assert sr.extract_summary_he({"summary_he": None}) == sr.MISSING_SUMMARY_HE


def test_format_review_body_places_summary_he_at_top() -> None:
    he_summary = "סיכום בעברית לבעל המוצר."
    body = sr.format_review_body(
        "bug-hunter",
        "APPROVED",
        "English summary.",
        [],
        overridden=False,
        summary_he=he_summary,
    )
    assert f'<div dir="rtl">\n\n{he_summary}\n\n</div>' in body
    assert body.index(he_summary) < body.index("English summary.")


def test_main_posts_review_with_fallback_when_summary_he_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch, json.dumps({"verdict": "APPROVED", "summary": "Good.", "findings": []}))
    bodies: list[str] = []

    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_a: 0)
    monkeypatch.setattr(sr, "post_review", lambda _r, _p, _s, _v, body: bodies.append(body))

    assert sr.main() == 0
    assert len(bodies) == 1
    assert sr.MISSING_SUMMARY_HE in bodies[0]


@pytest.mark.parametrize(
    ("model", "shown"),
    [("gemini-3.8-flash", True), ("", False), ("bad`\n## injected", False)],
)
def test_format_review_body_names_only_well_formed_models(model: str, shown: bool) -> None:
    body = sr.format_review_body(
        "bug-hunter",
        "APPROVED",
        "Clean.",
        [],
        overridden=False,
        summary_he=sr.MISSING_SUMMARY_HE,
        model=model,
    )
    assert ("Reviewed by" in body) is shown
    assert "injected" not in body


def test_main_puts_review_model_into_posted_body(monkeypatch: pytest.MonkeyPatch) -> None:
    posted: list[str] = []
    for name, value in {
        "REVIEW_RAW_OUTPUT": '{"verdict": "APPROVED", "summary": "Ok", "findings": []}',
        "REVIEWER_NAME": "bug-hunter",
        "REVIEW_MODEL": "gemini-3.8-flash",
        "APP_SLUG": "bug-hunter",
        "PR_NUMBER": "7",
        "REPO": "org/repo",
        "HEAD_SHA": "deadbeef",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sr, "count_previous_rejections", lambda *_args: 0)
    monkeypatch.setattr(sr, "post_review", lambda *args: posted.append(args[-1]))

    assert sr.main() == 0
    assert "Reviewed by `gemini-3.8-flash`." in posted[0]
