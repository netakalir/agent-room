import json
from pathlib import Path

import pytest
from agent_scripts import load_script

pi = load_script(".github/reviewers/prepare_input.py")


@pytest.mark.parametrize(
    "content",
    [
        "a" * 1000 + "\f" + "b" * 1000,
        "a" * 1000 + "\u2028" + "b" * 1000,
        "a" * 1000 + "\r" + "b" * 1000,
        "😀" * 1500,
    ],
)
def test_find_long_lines_catches_all_bypass_cases(tmp_path: Path, content: str) -> None:
    diff_path = tmp_path / "pr.diff"
    diff_path.write_bytes(content.encode("utf-8"))
    assert pi.find_long_lines(diff_path) == [1]


def test_find_long_lines_allows_lines_within_limit(tmp_path: Path) -> None:
    diff_path = tmp_path / "pr.diff"
    diff_path.write_bytes(("a" * 1900 + "\n" + "b" * 100 + "\r\n" + "😀" * 950).encode("utf-8"))
    assert pi.find_long_lines(diff_path) == []


def test_find_long_lines_replaces_invalid_utf8(tmp_path: Path) -> None:
    diff_path = tmp_path / "pr.diff"
    diff_path.write_bytes(b"ok\xffline")
    assert pi.find_long_lines(diff_path) == []


def test_fold_text_preserves_content_and_respects_utf16_limit() -> None:
    paragraph = "x" * 2100 + " ## DoD"
    folded = pi.fold_text(paragraph, max_units=1900)
    lines = pi.split_exact_lines(folded)
    assert len(lines) == 2
    assert all(pi.utf16_units(line) <= 1900 for line in lines)
    assert "## DoD" in folded
    assert "".join(lines) == paragraph


def test_fold_text_never_splits_surrogate_pair_emoji() -> None:
    text = "😀" * 1500
    folded = pi.fold_text(text, max_units=1900)
    lines = pi.split_exact_lines(folded)
    assert all(pi.utf16_units(line) <= 1900 for line in lines)
    assert "".join(lines) == text


def test_build_input_folds_body_and_commits_and_excludes_body_from_metadata(
    tmp_path: Path,
) -> None:
    (tmp_path / "pr.diff").write_text("diff --git a/a.py b/a.py\n+ok\n", encoding="utf-8")
    (tmp_path / "commits.txt").write_text("c" * 2500 + "\n", encoding="utf-8")
    body = "p" * 2100 + " ## DoD\n- [x] done"

    pi.build_input(
        input_dir=tmp_path,
        pr_number="49",
        pr_branch="chore/AR-49-gemini-reviewers",
        pr_title="AR-49: Gemini reviewers",
        pr_body=body,
    )

    body_lines = pi.split_exact_lines((tmp_path / "pr_body.md").read_text(encoding="utf-8"))
    commits_lines = pi.split_exact_lines((tmp_path / "commits.txt").read_text(encoding="utf-8"))
    metadata = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))

    assert all(pi.utf16_units(line) <= 1900 for line in body_lines)
    assert all(pi.utf16_units(line) <= 1900 for line in commits_lines)
    assert "## DoD" in "\n".join(body_lines)
    assert metadata == {
        "number": "49",
        "branch": "chore/AR-49-gemini-reviewers",
        "title": "AR-49: Gemini reviewers",
    }


def test_build_input_exits_on_long_diff_line(tmp_path: Path) -> None:
    (tmp_path / "pr.diff").write_bytes(("😀" * 1500).encode("utf-8"))
    (tmp_path / "commits.txt").write_text("short\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="UTF-16 units"):
        pi.build_input(
            input_dir=tmp_path,
            pr_number="49",
            pr_branch="chore/AR-49-gemini-reviewers",
            pr_title="AR-49: Gemini reviewers",
            pr_body="ok",
        )
