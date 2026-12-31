import json
import os
import re
import subprocess
import sys
from typing import Any

VALID_VERDICTS = {"APPROVED", "CHANGES_REQUESTED"}
VALID_SEVERITIES = {"blocker", "major", "minor"}
BLOCKING_SEVERITIES = {"blocker", "major"}
NEEDS_HUMAN_LABEL = "needs-human"
ROUND_LIMIT = 3
MISSING_SUMMARY_HE = "לא צורף סיכום בעברית."
MODEL_NAME_RE = re.compile(r"\A[a-z0-9.-]{1,64}\Z")
FENCED_JSON_RE = re.compile(r"\A```(?:json)?\s*\n(.*?)\n```\Z", re.DOTALL)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    stripped = raw_text.strip()
    if not stripped:
        raise ValueError("Empty reviewer output")

    match = FENCED_JSON_RE.match(stripped)
    candidate = match.group(1).strip() if match else stripped

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError("Reviewer output must be a single JSON object") from exc

    if not isinstance(parsed, dict):
        raise TypeError("Reviewer output JSON must be an object")

    return parsed


def extract_summary_he(payload: dict[str, Any]) -> str:
    value = payload.get("summary_he")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return MISSING_SUMMARY_HE


def validate_review_payload(
    payload: dict[str, Any],
) -> tuple[str, str, list[dict[str, Any]]]:
    verdict = payload.get("verdict")
    if verdict not in VALID_VERDICTS:
        raise ValueError(f"Invalid verdict: {verdict!r}")

    summary = payload.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("Summary must be a non-empty string")

    raw_findings = payload.get("findings")
    if not isinstance(raw_findings, list):
        raise TypeError("Findings must be a list")

    findings: list[dict[str, Any]] = []
    for item in raw_findings:
        if not isinstance(item, dict):
            raise TypeError("Each finding must be an object")
        severity = item.get("severity")
        title = item.get("title")
        detail = item.get("detail")
        file_path = item.get("file")
        line = item.get("line")

        if severity not in VALID_SEVERITIES:
            raise ValueError(f"Invalid finding severity: {severity!r}")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Finding title must be a non-empty string")
        if not isinstance(detail, str) or not detail.strip():
            raise ValueError("Finding detail must be a non-empty string")
        if file_path is not None and not isinstance(file_path, str):
            raise ValueError("Finding file must be a string or null")
        if line is not None and (not isinstance(line, int) or isinstance(line, bool)):
            raise ValueError("Finding line must be an integer or null")

        findings.append(
            {
                "severity": severity,
                "file": file_path,
                "line": line,
                "title": title.strip(),
                "detail": detail.strip(),
            }
        )

    return verdict, summary.strip(), findings


def enforce_verdict(verdict: str, findings: list[dict[str, Any]]) -> tuple[str, bool]:
    has_blocking = any(f["severity"] in BLOCKING_SEVERITIES for f in findings)
    if verdict == "APPROVED" and has_blocking:
        return "CHANGES_REQUESTED", True
    return verdict, False


def format_review_body(
    reviewer_name: str,
    verdict: str,
    summary: str,
    findings: list[dict[str, Any]],
    overridden: bool,
    summary_he: str,
    model: str = "",
) -> str:
    lines = [
        f"## {reviewer_name} review: `{verdict}`",
        "",
        "### סיכום לבעל המוצר",
        "",
        '<div dir="rtl">',
        "",
        summary_he,
        "",
        "</div>",
        "",
        summary,
    ]
    if MODEL_NAME_RE.match(model):
        lines.extend(["", f"Reviewed by `{model}`."])
    if overridden:
        note = (
            "Verdict was downgraded from `APPROVED` to `CHANGES_REQUESTED` "
            "because at least one `blocker` or `major` finding is present."
        )
        lines.extend(["", note])

    if findings:
        lines.extend(["", "### Findings", ""])
        for finding in findings:
            location = ""
            if finding["file"]:
                if finding["line"]:
                    location = f" (`{finding['file']}:{finding['line']}`)"
                else:
                    location = f" (`{finding['file']}`)"
            lines.append(f"- **[{finding['severity']}]** {finding['title']}{location}")
            lines.append(f"  {finding['detail']}")
    else:
        lines.extend(["", "No findings."])

    return "\n".join(lines)


def run_gh_api(args: list[str], stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", "api", *args],
        input=stdin_data,
        text=True,
        capture_output=True,
        check=False,
    )


def count_previous_rejections(repo: str, pr_number: str, app_slug: str) -> int:
    result = run_gh_api(
        [
            "--paginate",
            "--slurp",
            f"/repos/{repo}/pulls/{pr_number}/reviews?per_page=100",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to list PR reviews: {result.stderr.strip()}")

    pages = json.loads(result.stdout or "[]")
    bot_login = f"{app_slug}[bot]"
    rejections = 0
    for page in pages:
        if not isinstance(page, list):
            continue
        for review in page:
            user = review.get("user") or {}
            if user.get("login") == bot_login and review.get("state") == "CHANGES_REQUESTED":
                rejections += 1
    return rejections


def post_review(repo: str, pr_number: str, head_sha: str, verdict: str, body: str) -> None:
    event = "APPROVE" if verdict == "APPROVED" else "REQUEST_CHANGES"
    payload = json.dumps(
        {
            "commit_id": head_sha,
            "event": event,
            "body": body,
        }
    )
    result = run_gh_api(
        [
            "--method",
            "POST",
            f"/repos/{repo}/pulls/{pr_number}/reviews",
            "--input",
            "-",
        ],
        stdin_data=payload,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to submit PR review: {result.stderr.strip()}")


def add_needs_human_label(repo: str, pr_number: str) -> None:
    add_payload = json.dumps({"labels": [NEEDS_HUMAN_LABEL]})
    add_result = run_gh_api(
        [
            "--method",
            "POST",
            f"/repos/{repo}/issues/{pr_number}/labels",
            "--input",
            "-",
        ],
        stdin_data=add_payload,
    )
    if add_result.returncode != 0:
        raise RuntimeError(f"Failed to add label {NEEDS_HUMAN_LABEL}: {add_result.stderr.strip()}")


def main() -> int:
    raw_output = os.environ.get("REVIEW_RAW_OUTPUT", "")
    reviewer_name = os.environ["REVIEWER_NAME"]
    app_slug = os.environ["APP_SLUG"]
    pr_number = os.environ["PR_NUMBER"]
    repo = os.environ["REPO"]
    head_sha = os.environ["HEAD_SHA"]

    try:
        payload = extract_json_object(raw_output)
        verdict, summary, findings = validate_review_payload(payload)
    except (ValueError, TypeError) as exc:
        print(f"ERROR: Could not parse {reviewer_name} verdict: {exc}", file=sys.stderr)
        print(raw_output[:2000], file=sys.stderr)
        return 1

    summary_he = extract_summary_he(payload)
    verdict, overridden = enforce_verdict(verdict, findings)
    previous_rejections = count_previous_rejections(repo, pr_number, app_slug)

    if verdict == "CHANGES_REQUESTED" and previous_rejections + 1 >= ROUND_LIMIT:
        add_needs_human_label(repo, pr_number)

    body = format_review_body(
        reviewer_name,
        verdict,
        summary,
        findings,
        overridden,
        summary_he=summary_he,
        model=os.environ.get("REVIEW_MODEL", ""),
    )
    post_review(repo, pr_number, head_sha, verdict, body)

    if verdict == "APPROVED":
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
