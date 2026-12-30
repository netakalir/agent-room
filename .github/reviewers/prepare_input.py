import json
import os
import re
from pathlib import Path

MAX_LINE_UNITS = 1900
LINE_SPLIT_RE = re.compile(r"\r?\n")


def utf16_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def split_exact_lines(text: str) -> list[str]:
    return LINE_SPLIT_RE.split(text)


def fold_line(line: str, max_units: int = MAX_LINE_UNITS) -> list[str]:
    if utf16_units(line) <= max_units:
        return [line]

    chunks: list[str] = []
    current: list[str] = []
    current_units = 0
    for ch in line:
        ch_units = utf16_units(ch)
        if current and current_units + ch_units > max_units:
            chunks.append("".join(current))
            current = [ch]
            current_units = ch_units
        else:
            current.append(ch)
            current_units += ch_units

    if current:
        chunks.append("".join(current))
    return chunks


def fold_text(text: str, max_units: int = MAX_LINE_UNITS) -> str:
    folded_lines: list[str] = []
    for line in split_exact_lines(text):
        folded_lines.extend(fold_line(line, max_units))
    return "\n".join(folded_lines)


def find_long_lines(diff_path: Path, max_units: int = MAX_LINE_UNITS) -> list[int]:
    text = diff_path.read_bytes().decode("utf-8", "replace")
    return [
        index + 1
        for index, line in enumerate(split_exact_lines(text))
        if utf16_units(line) > max_units
    ]


def build_input(
    input_dir: Path,
    pr_number: str,
    pr_branch: str,
    pr_title: str,
    pr_body: str,
    max_units: int = MAX_LINE_UNITS,
) -> None:
    diff_path = input_dir / "pr.diff"
    too_long = find_long_lines(diff_path, max_units)
    if too_long:
        raise SystemExit(
            f"pr.diff has lines longer than {max_units} UTF-16 units "
            f"(first lines: {too_long[:5]}); failing instead of silently truncating in read_file."
        )

    commits_path = input_dir / "commits.txt"
    commits_text = commits_path.read_bytes().decode("utf-8", "replace")
    commits_path.write_text(fold_text(commits_text, max_units), encoding="utf-8")

    (input_dir / "pr_body.md").write_text(fold_text(pr_body, max_units), encoding="utf-8")

    metadata = {
        "number": pr_number,
        "branch": pr_branch,
        "title": pr_title,
    }
    (input_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> int:
    input_dir = Path(os.environ.get("INPUT_DIR", "input"))
    build_input(
        input_dir=input_dir,
        pr_number=os.environ["PR_NUMBER"],
        pr_branch=os.environ["PR_BRANCH"],
        pr_title=os.environ["PR_TITLE"],
        pr_body=os.environ.get("PR_BODY", ""),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
