import os
import sys
from pathlib import Path


def decide_gate(
    bug_hunter_result: str,
    scope_result: str,
    scope_required: str,
    review_result: str,
) -> tuple[int, bool, str]:
    if bug_hunter_result != "success":
        return 1, False, f"bug-hunter ended with status {bug_hunter_result}"
    if scope_result != "success":
        return 1, False, f"architect-scope ended with status {scope_result}"
    if scope_required == "false":
        return 0, False, "architect review not required for these paths"
    if scope_required == "true":
        if review_result != "success":
            return 1, False, f"architect-review ended with status {review_result}"
        return 0, True, ""
    return 1, False, f"unexpected architect-scope required value '{scope_required}'"


def main() -> int:
    exit_code, submit, message = decide_gate(
        os.environ.get("BUG_HUNTER_RESULT", ""),
        os.environ.get("SCOPE_RESULT", ""),
        os.environ.get("SCOPE_REQUIRED", ""),
        os.environ.get("REVIEW_RESULT", ""),
    )
    if exit_code != 0:
        print(f"::error::{message}", file=sys.stderr)
        return exit_code

    if message:
        print(message)

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        value = "true" if submit else "false"
        with Path(github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"submit={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
