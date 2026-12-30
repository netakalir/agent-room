import os
import sys
from pathlib import Path

SAFE_EXACT = {"README.md"}
SAFE_PREFIXES = (
    "docs/",
    "backend/tests/",
    "web/tests/",
    "web/src/",
)
EXCLUDED_EXACT = {"docs/wiki/CLAUDE.md"}
EXCLUDED_PREFIXES = ("docs/wiki/decisions/",)
UNSAFE_SEGMENTS = {"CLAUDE.md", ".claude", "package.json"}


def normalize_path(raw: str) -> str | None:
    if raw != raw.strip():
        return None
    cleaned = raw.removeprefix("./")
    if not cleaned:
        return None
    if cleaned.startswith("/") or "\\" in cleaned:
        return None
    parts = cleaned.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    return cleaned


def is_safe_path(raw: str) -> bool:
    path = normalize_path(raw)
    if path is None:
        return False
    if any(part in UNSAFE_SEGMENTS for part in path.split("/")):
        return False
    if path in EXCLUDED_EXACT or any(path.startswith(prefix) for prefix in EXCLUDED_PREFIXES):
        return False
    if path in SAFE_EXACT:
        return True
    return any(path.startswith(prefix) for prefix in SAFE_PREFIXES)


def is_architect_required(paths: list[str]) -> bool:
    non_empty = [path for path in paths if path != ""]
    if not non_empty:
        return True
    return not all(is_safe_path(path) for path in non_empty)


def main() -> int:
    raw_bytes = Path(sys.argv[1]).read_bytes() if len(sys.argv) == 2 else sys.stdin.buffer.read()

    raw_text = raw_bytes.decode("utf-8", "surrogateescape")
    required = is_architect_required(raw_text.split("\0"))
    value = "true" if required else "false"
    print(f"required={value}")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with Path(github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"required={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
