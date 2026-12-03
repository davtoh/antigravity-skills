#!/usr/bin/env python3
"""PreToolUse(Bash) hook enforcing AGENTS.md Rule 12 (no piped verifiers).

Denies a command only when BOTH hold: it runs a verifier (unittest, diagnose.py
ci/audit, plan_engine.py verify) AND it ends in a ``| head`` / ``| tail`` pipe
without ``pipefail``. Plain reads such as ``ls | head`` stay allowed.
"""
from __future__ import annotations

import json
import re
import sys

VERIFIER = re.compile(r"unittest|diagnose\.py\s+(?:ci|audit)\b|plan_engine\.py\s+verify\b")
TRAILING_PIPE = re.compile(r"\|\s*(?:head|tail)\b[^|;&]*$")


def violates(command: str) -> bool:
    """True when ``command`` pipes a verifier into head/tail without pipefail."""
    if "pipefail" in command:
        return False
    last = command.strip().splitlines()[-1] if command.strip() else ""
    return bool(VERIFIER.search(command) and TRAILING_PIPE.search(last))


def main() -> int:
    try:
        command = (json.load(sys.stdin).get("tool_input") or {}).get("command", "")
    except (ValueError, AttributeError):
        return 0
    if violates(str(command)):
        print("Rule 12: do not end a test/audit/verify command with | head/| tail (it hides the exit code). "
              "Redirect to a file and read it, or use `set -o pipefail`.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
