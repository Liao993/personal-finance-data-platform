#!/usr/bin/env python3
"""PostToolUse hook (Edit|Write): run the CI lint on each edited .py file.

Same rules as CI (syntax errors, undefined names). Exit code 2 after an edit
sends ruff's output back to Claude to fix. Skips quietly if ruff isn't installed.
"""
import json
import shutil
import subprocess
import sys


def main() -> int:
    try:
        path = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
    except (json.JSONDecodeError, AttributeError):
        return 0
    if not path.endswith(".py") or shutil.which("ruff") is None:
        return 0
    result = subprocess.run(
        ["ruff", "check", "--select", "E9,F63,F7,F82", path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(result.stdout or result.stderr, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
