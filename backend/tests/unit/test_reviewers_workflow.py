import re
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
        "if: \"!cancelled() && (steps.primary.outcome != 'success' "
        "|| steps.primary.outputs.summary == '')\""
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
