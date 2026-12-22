#!/usr/bin/env python3
"""PreToolUse hook (Bash): block commands that touch production or secrets.

A second lock behind the deny list in .claude/settings.json. Deny rules match
the start of a command, so `bash -c "..."` or `cd x && ../prod.sh` could slip
past them; this looks at the whole command. Exit code 2 blocks the command and
shows the message to Claude. Dev (./dev.sh, budget_db_dev, .env.example) is fine.
"""
from __future__ import annotations

import json
import re
import sys

BLOCKED = [
    (r"prod\.sh", "./prod.sh is for the owner only"),
    (r"budget_prod", "the budget_prod project is production"),
    (r"\.env(\.prod|\.dev)?(?![\w.])", ".env files hold secrets (.env.example is fine)"),
    (r"(^|[\s/'\"])(backups|service)/", "backups/ and service/ hold real data or keys"),
    (r"profiles\.yml(?!\.example)", "dbt/profiles.yml holds the DB password"),
    (r"secrets\.toml", ".streamlit/secrets.toml holds secrets"),
    (r"\bpg_(dump|restore)\b", "dumps and restores are the owner's job"),
]
# Prod containers are budget_db / budget_streamlit; dev ones end in _dev.
PROD_CONTAINER = re.compile(r"\bbudget_(db|streamlit)\b")
DEV_CONTAINER = re.compile(r"\bbudget_(db|streamlit)_dev\b")


def reason(command: str) -> str | None:
    for pattern, why in BLOCKED:
        if re.search(pattern, command):
            return why
    if re.search(r"\bdocker\b", command) and PROD_CONTAINER.search(command) \
            and not DEV_CONTAINER.search(command):
        return "budget_db / budget_streamlit are the production containers"
    return None


def main() -> int:
    try:
        command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    except (json.JSONDecodeError, AttributeError):
        print("guard_prod: could not read the hook input; blocking to be safe.", file=sys.stderr)
        return 2
    why = reason(command)
    if why:
        print(f"Blocked by .claude/hooks/guard_prod.py: {why}. Use the dev stack "
              "(./dev.sh) or ask the owner to run it.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
