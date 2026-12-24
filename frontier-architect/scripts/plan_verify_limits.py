"""How long `plan_engine verify` lets a verifier run, and why.

Order: `--timeout`, `PLAN_VERIFY_TIMEOUT`, `PLAN_VERIFY_FAST_TIMEOUT` (only `ci --fast`), then 3 times the last passing
run of the same command but never under 600 s, else the default. 0 or less disables the limit.
Durations are kept in ``.frontier/verify_durations.json`` (local).
"""

from pathlib import Path
import os
import re

from plan_state import get_frontier_dir, ledger_lock, load_json, save_json

MIN_LIMIT = 600.0
FAST_CI_LIMIT = 900.0
FACTOR = 3


def _store(root: Path) -> Path:
    return get_frontier_dir(root) / "verify_durations.json"


def _key(command: str) -> str:
    return " ".join(command.split())


def last_duration(root: Path, command: str) -> float | None:
    """Seconds the last passing run of ``command`` took, or None."""
    data = load_json(_store(root), {})
    value = data.get(_key(command)) if isinstance(data, dict) else None
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


def record_duration(root: Path, command: str, seconds: float) -> None:
    """Call only for a passing run: a failed or killed one says nothing about the time needed."""
    path = _store(root)
    with ledger_lock(path):
        data = load_json(path, {})
        data = data if isinstance(data, dict) else {}
        data[_key(command)] = max(round(seconds, 1), 0.1)  # 0 would read back as "no passing run"
        save_json(path, data)


def _env_limit(name: str) -> float | None:
    try:
        return float(os.environ.get(name, "").strip())
    except ValueError:
        return None


def _is_fast_ci(command: str) -> bool:
    return bool(re.search(r"\bdiagnose\.py\b[^\n]*\bci\b[^\n]*--fast\b", command)) and "--checks" not in command


def resolve_limit(flag: float | None, command: str, last: float | None) -> tuple[float | None, str]:
    """``(seconds or None for no limit, where the limit came from)``."""
    fast = _is_fast_ci(command)
    given = [(flag, "--timeout"), (_env_limit("PLAN_VERIFY_TIMEOUT"), "PLAN_VERIFY_TIMEOUT")]
    if fast:
        given.append((_env_limit("PLAN_VERIFY_FAST_TIMEOUT"), "PLAN_VERIFY_FAST_TIMEOUT"))
    for value, source in given:
        if value is not None:
            return (value if value > 0 else None), source
    if last is None:
        return (FAST_CI_LIMIT, "the default for ci --fast") if fast else (MIN_LIMIT, "the default")
    if FACTOR * last <= MIN_LIMIT:
        return MIN_LIMIT, f"the minimum; the last passing run took {last:.0f} s"
    return round(FACTOR * last), f"{FACTOR} times the last passing run, {last:.0f} s"
