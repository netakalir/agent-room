import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "reviewers.yml"
REVIEWERS = ["bug-hunter", "architect"]


def review_job(reviewer: str) -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index(f"\n  {reviewer}-review:\n")
    end = text.index(f"\n  {reviewer}:\n")
    return text[start:end]


def step(job: str, step_id: str) -> str:
    blocks = job.split("\n      - name: ")
    return next(block for block in blocks if f"\n        id: {step_id}\n" in block)


@pytest.mark.parametrize("reviewer", REVIEWERS)
def test_primary_attempt_is_bounded_and_does_not_fail_the_job(reviewer: str) -> None:
    primary = step(review_job(reviewer), "primary")
    assert "timeout-minutes:" in primary
    assert "continue-on-error: true" in primary


@pytest.mark.parametrize("reviewer", REVIEWERS)
def test_fallback_runs_only_on_technical_failure_and_can_fail_the_job(reviewer: str) -> None:
    fallback = step(review_job(reviewer), "fallback")
    assert (
        "if: \"!cancelled() && (steps.primary.outcome == 'failure' "
        "|| (steps.primary.outcome == 'success' "
        "&& steps.primary-log.outputs.usable != 'true'))\""
    ) in fallback
    assert "timeout-minutes:" in fallback
    assert "continue-on-error" not in fallback


@pytest.mark.parametrize("reviewer", REVIEWERS)
def test_job_limit_leaves_room_for_both_attempts(reviewer: str) -> None:
    job = review_job(reviewer)
    job_limit = int(re.search(r"\n    timeout-minutes: (\d+)\n", job).group(1))
    attempts = sum(
        int(re.search(r"timeout-minutes: (\d+)", step(job, step_id)).group(1))
        for step_id in ("primary", "fallback")
    )
    assert job_limit >= attempts + 5


@pytest.mark.parametrize("reviewer", REVIEWERS)
def test_fallback_model_differs_from_primary(reviewer: str) -> None:
    job = review_job(reviewer)
    primary = re.search(r"PRIMARY_MODEL: (\S+)", job).group(1)
    fallback = re.search(r"FALLBACK_MODEL: (\S+)", job).group(1)
    assert primary != fallback


def test_reviewers_use_different_primary_models() -> None:
    models = {re.search(r"PRIMARY_MODEL: (\S+)", review_job(r)).group(1) for r in REVIEWERS}
    assert len(models) == len(REVIEWERS)


def run_log_step(reviewer: str, workdir: Path, stdout: str | None) -> tuple[str, str]:
    script = textwrap.dedent(step(review_job(reviewer), "primary-log").split("run: |\n")[1])
    if stdout is not None:
        artifacts = workdir / "gemini-artifacts"
        artifacts.mkdir()
        (artifacts / "stdout.log").write_text(stdout, encoding="utf-8")
        (artifacts / "stderr.log").write_text(
            'warning\n{"error": {"type": "ApiError", "code": 503, "message": "hidden"}}\n',
            encoding="utf-8",
        )
    output = workdir / "github-output"
    output.touch()
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script.replace("pkill", "true")],
        cwd=workdir,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout, output.read_text(encoding="utf-8")


@pytest.mark.parametrize("reviewer", REVIEWERS)
@pytest.mark.parametrize(
    ("stdout", "usable"),
    [
        ('{"response": "{}", "stats": {"models": {}}}', True),
        ('{"response": ""}', False),
        ("not json", False),
        (None, False),
    ],
)
def test_log_step_marks_only_non_empty_responses_usable(
    reviewer: str, stdout: str | None, usable: bool, tmp_path: Path
) -> None:
    log, output = run_log_step(reviewer, tmp_path, stdout)
    assert ("usable=true" in output) is usable
    assert "hidden" not in log
    assert not (tmp_path / "gemini-artifacts").exists()
    if stdout is not None:
        assert '"code":503' in log
