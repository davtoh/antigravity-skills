#!/usr/bin/env python3
"""Classification, failure-snippet, and markdown-flag helpers for transcript_auditor."""

import re
from pathlib import Path
from typing import Any

_EXIT_RE = re.compile(r"(?:^|\n)Command exited with code (-?\d+)")
_USER_REQ_RE = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.DOTALL)
_COMPLAINT_Q_SRC = (
    r"didn['’]?t\s+(?:(?:i|we|you|it|they)\s+)?(?:get|see|find|receive|work|give|show|print|include|output|generate|produce|create|save|write|commit)|did\s+not\s+(?:get|see|find|work)"
    r"|not\s+getting|still\s+not|not\s+working|doesn['’]?t\s+work|does\s+not\s+work|forgot(?:ten)?|did\s+you\s+forget|not\s+seem\s+to\s+be\s+finishing|tak(?:e|es|ing)\s+so\s+(?:long|much\s+time)|took\s+so\s+long|never\s+(?:got|saw)"
)
_CORRECTION_RE = re.compile(rf"\b(no|instead|wrong|failed|don['’]?t|do not|stop|worthless|why did you|in interactive|{_COMPLAINT_Q_SRC})\b", re.I)
_BUG_SYMPTOM_RE = re.compile(r"\b(bug|broken|error|fail(?:ed|ing)?|crash(?:ed|ing)?|exception|overflow|black|blank|stuck|regression|/app-debugger)\b", re.I)
_WORKFLOW_REDIRECT_RE = re.compile(r"\b(agent|model|hydrogen|neon|opus|sonnet|flash|plan\s+mode|swarm|unchecked|cleanup|housekeeping)\b", re.I)
_REDIRECT_VERB_RE = re.compile(r"\b(switch|change\s+to)\b", re.I)
_FIRST_OVERRIDE_RE = re.compile(r"^(?:no\b|stop\b|wrong\b|don't\b|do not\b|actually\b|wait\b)", re.I)
_QUESTION_OPEN_RE = re.compile(
    r"^(?:can|could|would|will|is|are|do|does|did|how|what|which|where|when|should|help|ayuda|puedes|podr[ií]as|podr[ií]a|"
    r"es\s+verdad|c[oó]mo|qu[eé]|cu[aá]l|d[oó]nde|cu[aá]ndo|deber[ií]a)\b", re.I)
_BLAME_QUESTION_RE = re.compile(rf"\b(?:why\s+did\s+you|por\s+qu[eé]\s+hiciste|{_COMPLAINT_Q_SRC})\b", re.I)
_REGRESS_PROMPT_RE = re.compile(
    r"\b(?:check|compare|diff|audit)\b[^.\n]{0,60}\b(?:head|branch|pr\s*#?\d+)\b[^.\n]{0,40}\b(?:against|vs\.?|versus|to)\b[^.\n]{0,40}"
    r"\b(?:main|master|base|pr\s*#?\d+)\b[^.\n]{0,120}\b(?:regressions?|edge\s+cases?|evals?|tests?)\b", re.I)
_PASTED_RE = re.compile(r"<pasted_content\b[^>]*>.*?(?:</pasted_content>|\Z)", re.S)
_NOISE_PREFIXES = (
    "Created At:", "Completed At:", "Command output:", "Log: file:///",
    "<SYSTEM_MESSAGE>", "</SYSTEM_MESSAGE>", "YOU MUST TAKE ", "DO NOTHING ELSE.",
)
_GIT_GREP_RE = re.compile(r"\bgit(?:\s+(?:-[Cc]\s+\S+|--[\w-]+(?:=\S+)?))*\s+grep\b")
_EMPTY_NOISE_RE = re.compile(r"^(?:no output from the command\.?|exit code -?\d+\.?)$", re.I)
_USER_REJECTED_RE = re.compile(
    r"user doesn't want to proceed"
    r"|tool (?:use|call|execution) was (?:rejected|cancel+ed|denied by (?:the )?user)"
    r"|(?:rejected|cancel+ed|declined|aborted) by (?:the )?user"
    r"|user (?:rejected|declined|cancel+ed) (?:the |this )?(?:tool|command|action|edit)",
    re.I,
)
_DEBUG_RETRO_CMD_RE = re.compile(r'(?:^|[\s&;|("\'/\\])(?:run_diagnose|diagnose)\.py["\']?\s+debug-retro(?:\s|$)', re.I)
_RETRO_META_PROMPT_RE = re.compile(r"^\s*/frontier-architect\s+(?:retrospect(?:ive)?|audit|regress-audit)\b", re.I)
_SIG_GUESS_ERR_RE = re.compile(
    r"\b(?:TypeError|AttributeError)\b[^\n]*(?:"
    r"got an unexpected keyword argument"
    r"|missing \d+ required positional argument"
    r"|takes \d+ positional argument"
    r"|has no attribute)",
    re.I,
)
_PROBE_OR_BENCH_RE = re.compile(r"(?:probe|bench|python3?|py\.sh|py\.cmd|\.venv|scripts/| -c\b)", re.I)
SAID_MAX_CHARS, SAID_SHOWN = 300, 20
_INTERRUPT_RE = re.compile(r"\[Request interrupted by user[^\]]*\]")
_USER_CANCEL_RE = re.compile(
    r"\[Request interrupted by user[^\]]*\]|\bnever\s*mind\b|\bdon['’]?t\s+(?:proceed|continue|commit|apply|write|edit)\b"
    r"|\b(?:cancel|abort)\s+(?:it|this|that|everything|all|now|the\s+(?:task|plan|edit|change|command|run|session|operation))\b"
    r"|\bstop\s+(?:here|now|this|working|editing|everything)\b|^\s*(?:step\s+\d+:\s*)?(?:cancel|cancel+ed|abort|aborted|stop)[.!]*\s*$", re.I,
)
_HOOK_BLOCK_RE = re.compile(r"PreToolUse:\w+ hook (?:error|blocked)")
_COMMIT_HINT_CMD_RE = re.compile(  # other flags, with or without a value, may come before --commit
    r"\bcommit-hint(?:\s+--[\w-]+(?:(?:=|[ \t]+)(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"'-]\S*))?)*?\s+--commit\b|(?:^|\n)\s*commit:\s+\S", re.M)
_COMMIT_HINT_FILES_RE = re.compile(r"\bfiles:\s*\S", re.I)
_COMMIT_HINT_VERIFY_RE = re.compile(r"\bVerification:\s*\S")
_COMMIT_HINT_ID_RE = re.compile(r"--commit(?:=|[ \t]+)[0-9a-f]{8,16}\b", re.I)


def has_commit_hint_marker(text: str) -> bool:
    """True when assistant text includes a legacy or message-first commit-hint block."""
    return bool(text) and (
        "git commit" in text or "Suggested Commit" in text or bool(_COMMIT_HINT_CMD_RE.search(text))
        or bool(_COMMIT_HINT_FILES_RE.search(text) and _COMMIT_HINT_VERIFY_RE.search(text))
    )


def has_commit_hint_id(text: str) -> bool:
    """True when assistant text includes ``--commit <8-16 hex id>``."""
    return bool(text) and bool(_COMMIT_HINT_ID_RE.search(text))


def is_user_cancel_text(text: str) -> bool:
    """True when a follow-up user message explicitly cancels or interrupts the work."""
    body = "\n".join(_USER_REQ_RE.findall(text)) if text and _USER_REQ_RE.search(text) else text
    return bool(body) and bool(_USER_CANCEL_RE.search(" ".join(_PASTED_RE.sub(" ", body).split())))


def is_hook_block_text(text: str) -> bool:
    """True when tool output indicates a harness PreToolUse hook block or error."""
    return bool(_HOOK_BLOCK_RE.search(text[:400]))


def extract_user_said(content: str, idx: int, acc: dict[str, Any]) -> None:
    """Record every non-empty user message after the first prompt (no cue filter)."""
    if not acc["seen_first_user"]:
        return
    matches = _USER_REQ_RE.findall(content)
    body = "\n".join(matches) if matches else content
    typed = " ".join(_INTERRUPT_RE.sub(" ", _PASTED_RE.sub(" ", body)).split())
    if typed:
        acc.setdefault("user_said", []).append(f"step {idx}: {typed[:SAID_MAX_CHARS]}")


def append_parity_notes(r: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Render hook denials and post-opening user messages shared across Gemini and Claude rows."""
    if blocks := r.get("hook_blocks"):
        counted = int((r.get("failures") or {}).get("hook_fail") or 0)
        qualifier = "not counted in fails" if not counted else "(counted as hook_fail)" if counted >= len(blocks) else f"{counted} of them counted as hook_fail"
        notes.append(f"- NOTE {cid8}: {len(blocks)} hook denial(s), {qualifier}; classify each as correct deny or false positive")
        notes += [f"  - hook_block: {h}" for h in blocks]
    if said := r.get("user_said"):
        more = f" (+{len(said) - SAID_SHOWN} more)" if len(said) > SAID_SHOWN else ""
        notes.append(f"- USER SAID {cid8}: {len(said)} message(s) after the first prompt; judge each, no cue filter{more}")
        notes += [f"  - {s}" for s in said[:SAID_SHOWN]]


def is_debug_retro_cmd(cmd_line: str) -> bool:
    """Return True only for actual diagnose/run_diagnose debug-retro executions (not grep/help/prose)."""
    if not cmd_line or re.search(r"(?:--help|\s-h\b|\bgit\s+grep\b|\bSelect-String\b)", cmd_line, re.I):
        return False
    return bool(_DEBUG_RETRO_CMD_RE.search(cmd_line))


def is_debug_slash_prompt(content: str) -> bool:
    """Return True when USER_REQUEST invokes /app-debugger (ignoring retrospect/audit meta-prompts)."""
    m = _USER_REQ_RE.search(content)
    req = (m.group(1) if m else content).strip()
    return bool(req) and not _RETRO_META_PROMPT_RE.search(req) and bool(re.search(r"(?:^|\s)/app-debugger\b", req, re.I))


def is_user_rejected(content: str, status: str = "") -> bool:
    """True when the user declined or cancelled a tool call (not an agent defect or grade input)."""
    return status.upper() in ("REJECTED", "CANCELED", "CANCELLED") or bool(_USER_REJECTED_RE.search(content))


def compute_grade_cap(steps: int, total_failures: int) -> str:
    """Match frontier-architect plan_retro_integrity._grade_cap(steps, retries) rubric."""
    if steps > 140 or (steps > 100 and total_failures >= 2) or total_failures > 3:
        return "C"
    if steps > 60 or total_failures >= 2:
        return "B"
    return "A"


def is_cli_usage_error(content: str) -> bool:
    """Return True when output is an argparse/CLI usage error rather than a runtime defect."""
    low = content.lower()
    return any(tok in low for tok in (
        "error: unrecognized arguments", "error: the following arguments are required", "error: argument -",
    )) or ("usage:" in low and "error: argument " in low)


def is_signature_guess_error(text: str, cmd: str = "") -> bool:
    """True for TypeError/AttributeError kwarg, positional-arg, or attribute mismatches in probe/benchmark commands."""
    return bool(_SIG_GUESS_ERR_RE.search(text)) and bool(_PROBE_OR_BENCH_RE.search(cmd or text))


def _is_audit_catch(code: int, low: str, content: str, last_cmd: str) -> bool:
    """True when exit 1 represents a test, CI, regress-audit, or static-audit finding rather than a crash."""
    if code != 1 or is_cli_usage_error(content):
        return False
    has_audit_cmd = bool(re.search(
        r"(?:(?:run_)?diagnose\.py|\$[a-z_]\w*\b)[^\n]*\b(?:ci|regress-audit|audit|scan|probe\s+run|surface\s+--verify)\b"
        r"|plan_engine\.py[^\n]*\bverify\b"
        r"|(?:^|[\s&;|(])(?:ruff|mypy)\b",
        last_cmd, re.I | re.M,
    ))
    has_audit_marker = (
        "audit result: defects_found" in low
        or "--- contract verification (mismatches:" in low
        or "[mini-ci]" in low
        or "[mini_ci" in low
        or bool(re.search(r"\|\s*(?:critical|high|medium|low|info)\s*\|\s*ra-[a-z0-9-]+", low))
        or "| - | none | - | - | - | no findings | - |" in low
    )
    is_diag_tests = bool(re.search(r"(?:(?:run_)?diagnose\.py|\$[a-z_]\w*\b)[^\n]*\btests\b", last_cmd, re.I | re.M))
    is_test_runner = bool(re.search(r"\b(?:unittest|pytest)\b", last_cmd, re.I)) or is_diag_tests
    is_truncated = "truncated due to being too long" in (content[:2500] + content[-600:]).lower()
    raw_crash = any(tok in low for tok in ("can't open file", "no such file or directory", "modulenotfounderror", "syntaxerror"))
    has_runner_crash = raw_crash and not (is_truncated and is_diag_tests and "can't open file" not in low)
    is_tdd_fail = (
        bool(re.search(r"failed\s*\((?:failures|errors)=", low))
        or bool(re.search(r"fullyqualifiederrorid\s*:\s*(?:[\w-]+\s+)?(?:tests|unittest|pytest|probe)\s+failed", low))
        or (is_test_runner and (is_truncated or bool(re.search(r"(?:^|\s)-f(?:\s|$)", last_cmd, re.M))) and not has_runner_crash)
        or (has_audit_cmd and is_truncated and not has_runner_crash)
    )
    if is_tdd_fail and not has_runner_crash and (not last_cmd or is_test_runner or re.search(r"\b(?:run_)?diagnose\.py\b|\bplan_engine\.py\b", last_cmd, re.I)):
        return True
    return not has_runner_crash and (has_audit_cmd or has_audit_marker) and ("traceback" not in low or has_audit_marker or is_tdd_fail)


def _is_empty_cmd_output(content: str) -> bool:
    """True when command output has no payload lines beyond noise headers or exit lines."""
    for raw in content.splitlines():
        ln = raw.strip()
        if not ln or ln.startswith(_NOISE_PREFIXES) or _EXIT_RE.match(ln) or _EMPTY_NOISE_RE.match(ln):
            continue
        return False
    return True


def is_exempt_exit(content: str, last_cmd: str, code: int | None = None) -> bool:
    """True when exit code 1 represents expected zero-match/filter semantics rather than a failure."""
    if code is None:
        match = _EXIT_RE.search(content[:2500])
        if not match:
            return False
        code = int(match.group(1))
    if code != 1:
        return False
    if _GIT_GREP_RE.search(last_cmd) and "fatal:" not in content.lower() and _is_empty_cmd_output(content):
        return True
    if re.search(r"\bGet-ChildItem\b[^\n]*-ErrorAction\s+SilentlyContinue", last_cmd, re.I) and "Traceback" not in content:
        return True
    return "Select-Object -First" in last_cmd and "Traceback" not in content


def classify_result(content: str, status: str, last_cmd: str = "") -> str | None:
    """Classify a tool-result step as cmd_fail / audit_catch / edit_fail / read_fail, else None."""
    head = content[:2500] if ("<SYSTEM_MESSAGE>" in content[:200] or "truncated" in content[:350]) else content[:600]
    is_read_output = "Showing lines " in content[:220] or "Partial read " in content[:220]
    match = _EXIT_RE.search(head)
    if not match and not is_read_output and (re.search(r"failed\s*\((?:failures|errors)=", content.lower()) or "truncated due to being too long" in content.lower()):
        match = _EXIT_RE.search(content[-600:])
    if match and not is_read_output:
        code = int(match.group(1))
        if is_exempt_exit(content, last_cmd, code):
            return None
        if _is_audit_catch(code, content.lower(), content, last_cmd):
            return "audit_catch"
        return "cmd_fail" if code != 0 else None
    if status == "ERROR":
        return "edit_fail" if "target content not found" in content else ("read_fail" if ("file does not exist" in content or "failed to parse path" in content) else ("hook_fail" if "denied by pre-tool hook" in content.lower() else None))
    return None


def failure_snippet(content: str) -> str:
    """Extract a concise single-line failure snippet from tool output."""
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    body = [ln for ln in lines if not ln.startswith(_NOISE_PREFIXES)]
    non_exit = [ln for ln in body if not _EXIT_RE.match(ln)]
    priority = [ln for ln in non_exit if re.match(r"^(?:FAIL(?:ED)?\s*\(|(?:FAIL|ERROR|AssertionError|TypeError|ValueError|RuntimeError|ImportError|ModuleNotFoundError|plan_engine\.py.*error):)", ln)]
    if priority:
        return " ".join(priority[-1].split())[:90]
    chosen = non_exit[-1] if non_exit else (body[0] if body else "error")
    return " ".join(chosen.split())[:90]


def detect_manual_regress_prompt(text: str) -> bool:
    """True for a hand-typed branch-vs-base audit prompt (feeds the retro nudge toward /frontier-architect regress-audit)."""
    clean = " ".join(_PASTED_RE.sub(" ", text).split())
    return bool(clean) and "regress-audit" not in clean.lower() and bool(_REGRESS_PROMPT_RE.search(clean))


def is_plain_question(text: str) -> bool:
    """True for genuine questions ("can you help me ...?"); blame, override, and complaint questions still count as corrections."""
    return not (_FIRST_OVERRIDE_RE.match(text) or _BLAME_QUESTION_RE.search(text)) and (text.rstrip().endswith("?") or bool(_QUESTION_OPEN_RE.match(text)))


def extract_user_correction(content: str, idx: int, acc: dict[str, Any], cues: dict[str, Any] | None = None) -> None:
    """Capture bug/code corrections into ``user_corrections`` and model/workflow switches into ``workflow_redirects``.

    ``cues`` (from ``transcript_cues.load_cues``) replaces the English-only defaults; ``None`` keeps them.
    """
    cues = cues or {}
    bug, flow, verb, corr = (cues.get("bug_symptom", _BUG_SYMPTOM_RE), cues.get("workflow_redirect", _WORKFLOW_REDIRECT_RE),
                             cues.get("redirect_verb", _REDIRECT_VERB_RE), cues.get("correction", _CORRECTION_RE))
    is_first = not acc["seen_first_user"]
    acc["seen_first_user"] = True
    matches = _USER_REQ_RE.findall(content)
    body = "\n".join(matches) if matches else content
    clean_req = " ".join(_PASTED_RE.sub(" ", body).split())
    if not clean_req or (is_first and not _FIRST_OVERRIDE_RE.match(clean_req)):
        return
    if is_plain_question(clean_req):
        return
    is_redirect = flow.search(clean_req) and not bug.search(clean_req)
    if is_redirect and (corr.search(clean_req) or verb.search(clean_req)):
        redirects = acc.setdefault("workflow_redirects", [])
        if len(redirects) < 3:
            redirects.append(f"step {idx}: {clean_req[:110]}")
        return
    if len(acc["user_corrections"]) < 3 and corr.search(clean_req):
        acc["user_corrections"].append(f"step {idx}: {clean_req[:110]}")


def _append_commit_hint_flag(r: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Flag sessions that edited or wrote files without emitting a commit-hint block."""
    if r.get("plan_only_edits"):
        return
    checked = int((r.get("commit_check") or {}).get("checked") or 0)
    cancelled = bool(r.get("user_cancelled")) or any(is_user_cancel_text(c) for c in (r.get("user_corrections") or ()))
    if cancelled and checked == 0:
        return
    edits = sum(int((r.get("tool_calls") or {}).get(k, 0)) for k in ("edit_file", "write_file", "Edit", "Write"))
    if not edits or r.get("awaiting_user_answer"):
        return
    if not r.get("has_commit_hint"):
        notes.append(f"- FLAG {cid8}: {edits} file edit/write call(s) without commit-hint block")
    elif r.get("has_commit_hint_id") is False:
        notes.append(f"- FLAG {cid8}: commit-hint block omitted --commit <id> hash")


def _append_thrash_flags(r: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Append unescalated-thrash and signature-guess-thrash flags for one row."""
    samples = r.get("failure_samples") or []
    cli_errs = max(int(r.get("tooling_cli_fails") or 0), sum(1 for s in samples if "plan_engine.py" in s and "error:" in s))
    raw_cmd = (r.get("failures") or {}).get("cmd_fail")
    non_tdd_fails = sum(1 for s in samples if not re.search(r"unittest|AssertionError|FAILED\s*\(|plan_engine\.py|diagnose\.py.*error:|\[mini[-_]ci|\|\s*(?:info|medium|high|critical|-)\s*\|", s))
    cmd_fails = (int(raw_cmd) if raw_cmd is not None else int(r.get("total_failures") or 0)) - cli_errs
    if cmd_fails >= 4 and (not samples or non_tdd_fails >= 2) and not r.get("plan_only_edits") and not r.get("has_debug_retro") and not r.get("is_debug_session"):
        notes.append(f"- FLAG {cid8}: {r['total_failures']} failures without /app-debugger or debug-retro (unescalated thrash)")
    sig_guess = max(int(r.get("signature_guess_errors") or 0), sum(1 for s in samples if is_signature_guess_error(s)))
    if sig_guess >= 2:
        notes.append(f"- FLAG {cid8}: signature-guess-thrash ({sig_guess} TypeError/AttributeError kwarg/arg mismatches)")


def append_row_notes(r: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Append waste flags, failure samples, repeated reads, and user corrections for one row."""
    if r.get("awaiting_user_answer"):
        notes.append(f"- PAUSED {cid8}: awaiting user answer on {r.get('last_tool') or 'ask_question'}")
    if r.get("user_rejected", 0) >= 1:
        notes.append(f"- NOTE {cid8}: {r['user_rejected']} tool call(s) rejected by the user (not counted as failures)")
    if r["subagents"] and r["reads_after_subagent"] > 4:
        ov = ", ".join(f"{k} ({v}x)" if v > 1 else k for k, v in (r.get("subagent_overlap_files") or {}).items())
        notes.append(f"- FLAG {cid8}: {r['reads_after_subagent']} subagent duplicate reads ({r.get('reads_while_pending', 0)} pending + {r.get('subagent_overlap_reads', 0)} unedited overlap{f': {ov}' if ov else ''})")
    if r.get("schedule_while_subagent", 0) >= 1:
        notes.append(f"- FLAG {cid8}: {r['schedule_while_subagent']} schedule timer(s) while subagent pending (use reactive wakeup)")
    notes += [f"- FLAG {cid8}: step {e['step']} issued {e['calls']} parallel edits on {Path(e['path']).name}" for e in r["parallel_same_file_edits"]]
    if r.get("cdp_live_fallbacks", 0) >= 1:
        notes.append(f"- FLAG {cid8}: {r['cdp_live_fallbacks']} CDP --live->headless fallback(s) (live browser state bypassed)")
    if r.get("cdp_live_failures", 0) >= 1:
        notes.append(f"- FLAG {cid8}: {r['cdp_live_failures']} CDP --live handshake failure(s) (Chrome Allow prompt missed/stale DevToolsActivePort)")
    if r.get("changelog_adds", 0) >= 2:
        notes.append(f"- FLAG {cid8}: {r['changelog_adds']} changelog add calls in one session (premature fix clutter)")
    _append_commit_hint_flag(r, cid8, notes)
    if (r.get("failures") or {}).get("read_fail", 0) >= 2:
        notes.append(f"- FLAG {cid8}: {r['failures']['read_fail']} read_fail path-guess errors (use git grep/surface first)")
    _append_thrash_flags(r, cid8, notes)
    if r.get("is_debug_session") and int(r.get("steps") or 0) >= 20 and not r.get("has_debug_retro"):
        notes.append(f"- FLAG {cid8}: /app-debugger session ({r['steps']} steps) missing diagnose.py debug-retro closeout")
    notes += [f"- FAIL {cid8}: {s}" for s in r.get("failure_samples", [])]
    if r.get("plan_mode_calls"):
        notes.append(f"- FLAG {cid8}: called enter/exit_plan_mode ({r['plan_mode_calls']}x)")
    if int(r.get("steps") or 0) > 200 and r.get("plan_mode_calls"):
        notes.append(f"- FLAG {cid8}: {r['steps']} steps with plan_mode transitions (multi-milestone collapse risk)")
    if reps := ", ".join(f"{Path(p).name} ({n}x)" for p, n in (r.get("repeated_reads") or {}).items() if n >= 2):
        notes.append(f"- REPEAT {cid8}: {reps}")
    notes += [f"- PATTERN {cid8}: {pt} (suggest /frontier-architect regress-audit)" for pt in r.get("patterns", [])]
    notes += [f"- CORRECTION {cid8}: {c}" for c in r.get("user_corrections", [])]
    notes += [f"- REDIRECT {cid8}: {c}" for c in r.get("workflow_redirects", [])]
    append_parity_notes(r, cid8, notes)
