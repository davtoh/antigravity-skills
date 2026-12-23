"""Passed and failed test totals read from a verifier's output."""

import re

_CI_TOTAL = re.compile(r"^\[mini-ci\] TOTAL: (\d+) passed, (\d+) failed", re.MULTILINE)
_UNITTEST_OK = re.compile(r"^Ran (\d+) tests?[^\n]*\n\nOK", re.MULTILINE)
_UNITTEST_FAILED = re.compile(r"^FAILED \((.*)\)", re.MULTILINE)


def _first_int(pattern: str, text: str) -> int:
    match = re.search(pattern, text)
    return int(match.group(1)) if match else 0


def _parse_test_counts(output: str) -> tuple[int, int]:
    """``(passed, failed)``: the last total `diagnose.py ci` printed, else the sum of every unittest summary, else pytest's."""
    if totals := _CI_TOTAL.findall(output):
        return int(totals[-1][0]), int(totals[-1][1])
    passed = sum(int(n) for n in _UNITTEST_OK.findall(output))
    failed = sum(int(n) for detail in _UNITTEST_FAILED.findall(output) for n in re.findall(r"\b(?:failures|errors)=(\d+)", detail))
    if passed or failed:
        return passed, failed
    return _first_int(r"(\d+)\s+passed", output), _first_int(r"(\d+)\s+failed", output) + _first_int(r"(\d+)\s+errors?", output)
