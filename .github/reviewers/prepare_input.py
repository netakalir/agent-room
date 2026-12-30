import json
import os
import re
from pathlib import Path

MAX_LINE_UNITS = 1900
MAX_PART_LINES = 1800
MAX_PART_BYTES = 50_000
MAX_TOTAL_BYTES = 200_000
LINE_SPLIT_RE = re.compile(r"\r?\n")
GIT_QUOTED_PAIR_RE = re.compile(r'\A"(?:\\.|[^"\\])*" "(?:\\.|[^"\\])*"\Z')
GIT_ESCAPE_RE = re.compile(r"\\([0-7]{3}|[abfnrtv\\\"])")
GIT_SIMPLE_ESCAPES = {
    "a": b"\a",
    "b": b"\b",
    "f": b"\f",
    "n": b"\n",
    "r": b"\r",
    "t": b"\t",
    "v": b"\v",
    "\\": b"\\",
    '"': b'"',
}


def utf16_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def utf8_bytes(text: str) -> int:
    return len(text.encode("utf-8"))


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


def _unquote_git_path(token: str) -> str:
    inner = token[1:-1]
    raw = bytearray()
    pos = 0
    for match in GIT_ESCAPE_RE.finditer(inner):
        raw.extend(inner[pos : match.start()].encode("utf-8"))
        esc = match.group(1)
        if len(esc) == 3:
            raw.append(int(esc, 8))
        else:
            raw.extend(GIT_SIMPLE_ESCAPES[esc])
        pos = match.end()
    raw.extend(inner[pos:].encode("utf-8"))
    return raw.decode("utf-8", "replace")


def _extract_diff_file(line: str) -> str:
    rest = line.removeprefix("diff --git ").strip()
    if GIT_QUOTED_PAIR_RE.match(rest):
        tokens = re.findall(r'"(?:\\.|[^"\\])*"', rest)
        decoded = _unquote_git_path(tokens[1])
        return decoded.removeprefix("b/")

    if rest.startswith("a/"):
        body = rest[2:]
        if len(body) >= 3 and (len(body) - 3) % 2 == 0:
            half = (len(body) - 3) // 2
            if body[half : half + 3] == " b/" and body[:half] == body[half + 3 :]:
                return body[half + 3 :]

    if " b/" in rest:
        return rest.rsplit(" b/", 1)[1]
    return rest or "<unknown>"


def find_long_lines(
    diff_path: Path,
    max_units: int = MAX_LINE_UNITS,
) -> list[tuple[int, str]]:
    text = diff_path.read_bytes().decode("utf-8", "replace")
    current_file = "<unknown>"
    hits: list[tuple[int, str]] = []
    for index, line in enumerate(split_exact_lines(text)):
        if line.startswith("diff --git "):
            current_file = _extract_diff_file(line)
        if utf16_units(line) > max_units:
            hits.append((index + 1, current_file))
    return hits


def split_into_parts(
    text: str,
    max_lines: int = MAX_PART_LINES,
    max_bytes: int = MAX_PART_BYTES,
) -> list[str]:
    lines = split_exact_lines(text)
    parts: list[str] = []
    current_lines: list[str] = []
    current_bytes = 0

    for line in lines:
        line_bytes = utf8_bytes(line)
        added_bytes = line_bytes if not current_lines else line_bytes + 1
        would_exceed_lines = len(current_lines) >= max_lines
        would_exceed_bytes = bool(current_lines) and (current_bytes + added_bytes > max_bytes)
        if current_lines and (would_exceed_lines or would_exceed_bytes):
            parts.append("\n".join(current_lines))
            current_lines = [line]
            current_bytes = line_bytes
        else:
            current_lines.append(line)
            current_bytes += added_bytes

    parts.append("\n".join(current_lines))
    return parts


def _write_parts(
    input_dir: Path,
    filename: str,
    text: str,
    max_lines: int,
    max_bytes: int,
) -> list[str]:
    parts = split_into_parts(text, max_lines=max_lines, max_bytes=max_bytes)
    written: list[str] = []
    for index, part_text in enumerate(parts, start=1):
        part_name = f"{filename}.part-{index:03d}"
        (input_dir / part_name).write_text(part_text, encoding="utf-8")
        written.append(f"input/{part_name}")
    return written


def build_input(
    input_dir: Path,
    pr_number: str,
    pr_branch: str,
    pr_title: str,
    pr_body: str,
    max_units: int = MAX_LINE_UNITS,
    max_part_lines: int = MAX_PART_LINES,
    max_part_bytes: int = MAX_PART_BYTES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
) -> dict[str, list[str]]:
    diff_path = input_dir / "pr.diff"
    too_long = find_long_lines(diff_path, max_units)
    if too_long:
        summary = ", ".join(f"line {line_no} in {file_name}" for line_no, file_name in too_long[:5])
        raise SystemExit(
            f"pr.diff has lines longer than {max_units} UTF-16 units "
            f"(first: {summary}); failing instead of silently truncating in read_file."
        )

    diff_text = diff_path.read_bytes().decode("utf-8", "replace")
    commits_path = input_dir / "commits.txt"
    commits_text = commits_path.read_bytes().decode("utf-8", "replace")
    commits_folded = fold_text(commits_text, max_units)
    body_folded = fold_text(pr_body, max_units)

    total_bytes = utf8_bytes(diff_text) + utf8_bytes(commits_folded) + utf8_bytes(body_folded)
    if total_bytes > max_total_bytes:
        raise SystemExit(
            f"Total review input size is {total_bytes} bytes, exceeding the "
            f"{max_total_bytes}-byte limit; failing closed so earlier rules and "
            "diff parts are not collapsed from context."
        )

    diff_parts = _write_parts(input_dir, "pr.diff", diff_text, max_part_lines, max_part_bytes)
    diff_path.unlink()

    commits_parts = _write_parts(
        input_dir,
        "commits.txt",
        commits_folded,
        max_part_lines,
        max_part_bytes,
    )
    commits_path.unlink()

    body_parts = _write_parts(
        input_dir,
        "pr_body.md",
        body_folded,
        max_part_lines,
        max_part_bytes,
    )

    parts = {
        "pr_body": body_parts,
        "commits": commits_parts,
        "pr_diff": diff_parts,
    }
    metadata = {
        "number": pr_number,
        "branch": pr_branch,
        "title": pr_title,
        "parts": parts,
    }
    (input_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return parts


def _read_pr_body() -> str:
    event_path = os.environ["GITHUB_EVENT_PATH"]
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    pull_request = event.get("pull_request") or {}
    return str(pull_request.get("body") or "")


def main() -> int:
    input_dir = Path(os.environ.get("INPUT_DIR", "input"))
    build_input(
        input_dir=input_dir,
        pr_number=os.environ["PR_NUMBER"],
        pr_branch=os.environ["PR_BRANCH"],
        pr_title=os.environ["PR_TITLE"],
        pr_body=_read_pr_body(),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
