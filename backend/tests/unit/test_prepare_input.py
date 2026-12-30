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
    assert pi.find_long_lines(diff_path) == [(1, "<unknown>")]


def test_find_long_lines_reports_nearest_diff_git_file(tmp_path: Path) -> None:
    diff_path = tmp_path / "pr.diff"
    diff_path.write_text(
        "diff --git a/a.py b/a.py\n+ok\ndiff --git a/src/bad.py b/src/bad.py\n+" + "x" * 2000,
        encoding="utf-8",
    )
    assert pi.find_long_lines(diff_path) == [(4, "src/bad.py")]


def test_extract_diff_file_handles_space_b_slash_and_quoted_hebrew() -> None:
    space_b_line = "diff --git a/dir b/file.py b/dir b/file.py"
    assert pi._extract_diff_file(space_b_line) == "dir b/file.py"

    hebrew_line = 'diff --git "a/docs/\\327\\220.md" "b/docs/\\327\\220.md"'
    assert pi._extract_diff_file(hebrew_line) == "docs/א.md"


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


def test_split_into_parts_respects_utf8_bytes_with_multibyte_text() -> None:
    text = "\n".join(f"שלום {i} 😀" for i in range(400))
    parts = pi.split_into_parts(text, max_lines=1800, max_bytes=2000)
    assert len(parts) > 1
    assert all(pi.utf8_bytes(part) <= 2000 for part in parts)
    assert all(len(pi.split_exact_lines(part)) <= 1800 for part in parts)
    assert "\n".join(parts) == text


def test_split_into_parts_respects_line_limit() -> None:
    text = "\n".join(f"line-{i}" for i in range(45))
    parts = pi.split_into_parts(text, max_lines=20, max_bytes=50_000)
    assert len(parts) == 3
    assert [len(pi.split_exact_lines(p)) for p in parts] == [20, 20, 5]
    assert "\n".join(parts) == text


def test_build_input_creates_parts_removes_unsplit_and_writes_manifest(
    tmp_path: Path,
) -> None:
    diff_lines = ["diff --git a/big.py b/big.py"] + [f"+שורה_{i}" for i in range(2500)]
    diff_text = "\n".join(diff_lines)
    (tmp_path / "pr.diff").write_text(diff_text, encoding="utf-8")
    (tmp_path / "commits.txt").write_text("c" * 2500 + "\n", encoding="utf-8")
    body = "p" * 2100 + " ## DoD\n- [x] done"

    parts = pi.build_input(
        input_dir=tmp_path,
        pr_number="49",
        pr_branch="chore/AR-49-gemini-reviewers",
        pr_title="AR-49: Gemini reviewers",
        pr_body=body,
    )

    assert not (tmp_path / "pr.diff").exists()
    assert not (tmp_path / "commits.txt").exists()
    assert len(parts["pr_diff"]) >= 2

    reassembled_diff = "\n".join(
        (tmp_path / Path(rel).name).read_text(encoding="utf-8") for rel in parts["pr_diff"]
    )
    assert reassembled_diff == diff_text

    for group in parts.values():
        for rel in group:
            part_path = tmp_path / Path(rel).name
            content = part_path.read_text(encoding="utf-8")
            assert pi.utf8_bytes(content) <= pi.MAX_PART_BYTES
            assert len(pi.split_exact_lines(content)) <= pi.MAX_PART_LINES

    metadata = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
    assert metadata == {
        "number": "49",
        "branch": "chore/AR-49-gemini-reviewers",
        "title": "AR-49: Gemini reviewers",
        "parts": parts,
    }


def test_build_input_exits_when_total_size_exceeds_limit(tmp_path: Path) -> None:
    diff_text = "diff --git a/big.py b/big.py\n" + "\n".join("+" + "x" * 100 for _ in range(2000))
    (tmp_path / "pr.diff").write_text(diff_text, encoding="utf-8")
    (tmp_path / "commits.txt").write_text("short\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="200000-byte limit"):
        pi.build_input(
            input_dir=tmp_path,
            pr_number="49",
            pr_branch="chore/AR-49-gemini-reviewers",
            pr_title="AR-49: Gemini reviewers",
            pr_body="ok",
        )


def test_build_input_exits_with_filename_on_long_diff_line(tmp_path: Path) -> None:
    diff_text = "diff --git a/src/long.py b/src/long.py\n" + ("😀" * 1500)
    (tmp_path / "pr.diff").write_bytes(diff_text.encode("utf-8"))
    (tmp_path / "commits.txt").write_text("short\n", encoding="utf-8")

    with pytest.raises(SystemExit, match=r"line 2 in src/long\.py"):
        pi.build_input(
            input_dir=tmp_path,
            pr_number="49",
            pr_branch="chore/AR-49-gemini-reviewers",
            pr_title="AR-49: Gemini reviewers",
            pr_body="ok",
        )


def test_main_reads_body_from_github_event_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "pr.diff").write_text("diff --git a/a.py b/a.py\n+ok\n", encoding="utf-8")
    (input_dir / "commits.txt").write_text("abc init\n", encoding="utf-8")

    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps({"pull_request": {"body": "Line from event\n## DoD\n- [x] ok"}}),
        encoding="utf-8",
    )

    monkeypatch.setenv("INPUT_DIR", str(input_dir))
    monkeypatch.setenv("PR_NUMBER", "7")
    monkeypatch.setenv("PR_BRANCH", "feat/AR-7-test")
    monkeypatch.setenv("PR_TITLE", "AR-7: test")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    monkeypatch.delenv("PR_BODY", raising=False)

    assert pi.main() == 0
    metadata = json.loads((input_dir / "metadata.json").read_text(encoding="utf-8"))
    body_part = input_dir / Path(metadata["parts"]["pr_body"][0]).name
    assert body_part.read_text(encoding="utf-8") == "Line from event\n## DoD\n- [x] ok"


def test_main_handles_null_body_in_event(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "pr.diff").write_text("diff --git a/a.py b/a.py\n+ok\n", encoding="utf-8")
    (input_dir / "commits.txt").write_text("abc init\n", encoding="utf-8")

    event_file = tmp_path / "event.json"
    event_file.write_text(json.dumps({"pull_request": {"body": None}}), encoding="utf-8")

    monkeypatch.setenv("INPUT_DIR", str(input_dir))
    monkeypatch.setenv("PR_NUMBER", "8")
    monkeypatch.setenv("PR_BRANCH", "feat/AR-8-empty")
    monkeypatch.setenv("PR_TITLE", "AR-8: empty")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))

    assert pi.main() == 0
    metadata = json.loads((input_dir / "metadata.json").read_text(encoding="utf-8"))
    body_part = input_dir / Path(metadata["parts"]["pr_body"][0]).name
    assert body_part.read_text(encoding="utf-8") == ""
