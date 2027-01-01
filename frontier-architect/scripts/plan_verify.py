#!/usr/bin/env python3
"""OS-agnostic verification command normalization and execution for plan_engine."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import uuid

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from plan_milestone_verify import record_result, resolve_command
from plan_parser import parse_plan_markdown, slugify
from plan_verify_limits import last_duration, record_duration, resolve_limit
from plan_test_counts import _parse_test_counts
from plan_verify_parallel import flaky_files, parallel_command
from plan_state import _calc_active_milestone, get_frontier_dir, ledger_lock, load_json, resolve_plan_path, save_json


def _extract_leading_env(cmd: str) -> tuple[dict[str, str], str]:
    """Extract leading POSIX VAR=VAL assignments so Windows shell=True runs cleanly."""
    extra_env: dict[str, str] = {}
    rest = cmd.lstrip()
    while True:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=([^\s'\"]+)\s+(.+)$", rest)
        if not m:
            break
        extra_env[m.group(1)] = m.group(2)
        rest = m.group(3).lstrip()
    return extra_env, rest


def _resolve_venv_python(root: Path) -> str | None:
    """Return relative virtualenv python path if .venv/venv/env exists under root."""
    rel_candidates = (
        (".venv\\Scripts\\python.exe", "venv\\Scripts\\python.exe", "env\\Scripts\\python.exe")
        if os.name == "nt"
        else (".venv/bin/python", "venv/bin/python", "env/bin/python")
    )
    for rel in rel_candidates:
        if (root / rel.replace("\\", "/")).is_file():
            return rel
    return None


def _host_python() -> str:
    """Quoted path of the interpreter running plan_engine; used when no venv exists (bare ``python`` may be Python 2)."""
    exe = sys.executable
    return f'"{exe}"' if exe and os.name == "nt" else shlex.quote(exe) if exe else "python3"


def _resolve_missing_skill_script(rest: str, root: Path) -> str:
    """Resolve repo-relative skills/<name>/... tokens to sibling skills dir when absent under root."""
    skills_root = _SCRIPTS_DIR.parent.parent

    def _repl(match: re.Match[str]) -> str:
        rel = match.group(1)
        if (root / rel).is_file():
            return match.group(0)
        cand = skills_root / rel.removeprefix("skills/")
        return f'"{cand}"' if cand.is_file() else match.group(0)

    return re.sub(r'(?<!["\\/])(skills/[a-z0-9_-]+/[^\s"\']+)', _repl, rest)


def _split_compound_commands(cmd: str) -> list[str]:
    """Split ';'-chained commands outside quotes and filter PowerShell $LASTEXITCODE guards."""
    parts, buf, in_q = [], [], ""
    for i, ch in enumerate(cmd):
        if in_q:
            if ch == in_q and (i == 0 or cmd[i - 1] != "\\"):
                in_q = ""
            buf.append(ch)
        elif ch in ('"', "'"):
            in_q = ch
            buf.append(ch)
        elif ch == ";":
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p and not re.match(r"^if\s*\(\s*`?\$LASTEXITCODE\b", p, re.I)]


def _rewrite_sh_py_cmd(rest: str) -> str | None:
    """Rewrite leading ``<path>/py.sh`` arguments of ``sh`` to ``<path>\\py.cmd`` on Windows."""
    s = rest.lstrip()
    if not s:
        return None
    quote = s[0] if s[0] in ('"', "'") else ""
    if quote:
        end = s.find(quote, 1)
        if end == -1:
            return None
        tok, tail = s[1:end], s[end + 1 :]
    else:
        parts = s.split(None, 1)
        tok, tail = parts[0], (" " + parts[1] if len(parts) > 1 else "")
    norm = tok.replace("\\", "/")
    if norm != "py.sh" and not norm.endswith("/py.sh"):
        return None
    if norm.startswith(("$HOME/", "${HOME}/", "~/")):
        home = (os.environ.get("HOME") or str(Path.home())).rstrip("\\/")
        tok = home + norm[norm.index("/") :]
    cmd_tok = (tok[:-3] + ".cmd").replace("/", "\\")
    return f"{quote}{cmd_tok}{quote}{tail}"


def _normalize_verify_cmd(cmd: str, root: Path) -> str:
    """Normalize leading python/pytest/venv paths for the host OS while preserving arguments."""
    if not cmd.strip():
        return cmd
    sub_cmds = _split_compound_commands(cmd)
    if len(sub_cmds) > 1:
        return " && ".join(_normalize_verify_cmd(sc, root) for sc in sub_cmds)
    stripped = cmd.lstrip()
    quote = stripped[0] if stripped[0] in ('"', "'") else ""
    if quote:
        end_idx = stripped.find(quote, 1)
        if end_idx == -1:
            return cmd
        first_token, rest = stripped[1:end_idx], stripped[end_idx + 1 :]
    else:
        parts = stripped.split(None, 1)
        first_token, rest = parts[0], (" " + parts[1] if len(parts) > 1 else "")
    rest = _resolve_missing_skill_script(rest, root)
    if first_token in ("python", "python3"):
        venv_py = _resolve_venv_python(root)
        return f"{venv_py}{rest}" if venv_py else f"{_host_python()}{rest}"
    if first_token == "pytest":
        venv_py = _resolve_venv_python(root)
        return f"{venv_py} -m pytest{rest}" if venv_py else cmd
    if os.name == "nt" and first_token == "sh":
        if rewritten := _rewrite_sh_py_cmd(rest):
            return rewritten
    if os.name != "nt" or "/" not in first_token:
        return cmd
    clean = first_token.removeprefix("./")
    if clean in (".venv/bin/python", "venv/bin/python", "env/bin/python"):
        win_py = root / clean.split("/")[0] / "Scripts" / "python.exe"
        if win_py.is_file():
            first_token = first_token.replace("/bin/python", "\\Scripts\\python.exe").replace("/", "\\")
    elif clean.startswith((".venv/", "venv/", "env/")) or (root / clean.replace("/", "\\")).exists():
        first_token = first_token.replace("/", "\\")
    return f"{quote}{first_token}{quote}{rest}"


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """Terminate a timed-out verifier process and its children cross-platform."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    try:
        proc.kill()
        proc.wait(timeout=2.0)
    except Exception:
        pass


def _stream_verifier_process(
    exec_cmd: str, root: Path, run_env: dict[str, str], timeout: float | None, source: str = "--timeout"
) -> tuple[int, str]:
    """Stream verifier stdout/stderr live while capturing output and enforcing timeout."""
    chunks: list[str] = []
    proc = subprocess.Popen(
        exec_cmd, shell=True, cwd=root, env=run_env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )

    def _drain() -> None:
        if proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                chunks.append(line)
        finally:
            proc.stdout.close()

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()
    try:
        rc = proc.wait(timeout=timeout)
        reader.join(timeout=2.0)
        return rc, "".join(chunks)
    except subprocess.TimeoutExpired:
        _terminate_process_tree(proc)
        reader.join(timeout=2.0)
        msg = (
            f"\n[TIMEOUT] Verifier exceeded {timeout:g} s (limit from {source}). If partial output shows active test progress, "
            "re-run with a higher --timeout (0 disables); otherwise check for un-signaled events or blocking I/O.\n"
        )
        sys.stdout.write(msg)
        sys.stdout.flush()
        return 124, "".join(chunks) + msg


def _run_dirs(root: Path) -> set[Path]:
    base = root / ".diagnostics" / "runs"
    return {d for d in base.iterdir() if d.is_dir()} if base.is_dir() else set()


_BAD_RUN_STATUSES = ("error", "timeout", "killed")
VERIFY_ID_ENV = "FRONTIER_VERIFY_ID"  # diagnose.py (run_state.py) stores it as `verify_id` in the run's state


def _own_runs(root: Path, before: set[Path], verify_id: str) -> Iterator[tuple[Path, dict]]:
    """New diagnose runs (oldest first) that this verifier started; one started beside it carries another id or none."""
    for d in sorted(_run_dirs(root) - before):
        try:
            st = json.loads((d / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(st, dict) and st.get("verify_id") == verify_id:
            yield d, st


def _consume_run_state(root: Path, before: set[Path], verify_id: str) -> dict:
    """Merge every diagnose run the verifier started (oldest first).

    Keeps the newest run's id/stage, joins all logs into `output` (per-run logs in `outputs`)
    and reports the first failing run's status/exit_code so one bad run fails the verify.
    """
    runs: list[dict] = []
    for d, st in _own_runs(root, before, verify_id):
        log = d / "output.log"
        st["output"] = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
        runs.append(st)
    if not runs:
        return {}
    merged = dict(runs[-1])
    merged["outputs"] = [r["output"] for r in runs]
    merged["output"] = "\n".join(o for o in merged["outputs"] if o)
    merged["run_ids"] = [r.get("id") for r in runs]
    bad = next((r for r in runs if r.get("status") in _BAD_RUN_STATUSES), None)
    if bad is not None:
        merged["status"], merged["exit_code"] = bad["status"], bad.get("exit_code")
    return merged


def _sum_test_counts(outputs: list[str]) -> tuple[int, int]:
    """Sum `_parse_test_counts` across per-run logs (each log holds its own summary)."""
    counts = [_parse_test_counts(o) for o in outputs]
    return sum(c[0] for c in counts), sum(c[1] for c in counts)


def _verify_target(root: Path, args: argparse.Namespace) -> tuple[str, str, int]:
    """``(command, plan slug, milestone)`` to verify; the slug is empty without a plan."""
    plan_p = resolve_plan_path(root, args.plan)
    if not plan_p:
        return args.command or "", "", 0
    content, slug = plan_p.read_text(encoding="utf-8"), slugify(plan_p.stem)
    index = getattr(args, "milestone", None) or _calc_active_milestone(parse_plan_markdown(content)["milestones"])
    return args.command or resolve_command(root, slug, content, index), slug, index


def _mark_orphaned_runs_timeout(root: Path, before: set[Path], verify_id: str) -> None:
    """Mark each run of this verifier that is still ``running`` as ``timeout`` (exit 124)."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for d, st in _own_runs(root, before, verify_id):
        if st.get("status") == "running" and st.get("exit_code") is None:
            st.update(status="timeout", stage="timeout", exit_code=124, last_progress_at=now)
            (d / "state.json").write_text(json.dumps(st, indent=2), encoding="utf-8", newline="\n")


def cmd_verify(root: Path, args: argparse.Namespace) -> int:
    """Run the active milestone's verifier and record the result for that milestone."""
    cmd, slug, index = _verify_target(root, args)
    if not cmd:
        where = f"Milestone {index} of '{slug}'" if slug else "this workspace"
        print(f"[plan_engine] Error: No verification command found for {where}. Pass --command \"<cmd>\", or add a line to the milestone: Verifier: `<cmd>`")
        return 1
    extra_env, stripped_cmd = _extract_leading_env(cmd)
    exec_cmd = _normalize_verify_cmd(parallel_command(stripped_cmd, root), root)
    run_env = dict(os.environ)
    run_env.setdefault("PYTHONUNBUFFERED", "1")
    verify_id = uuid.uuid4().hex
    run_env.update({**extra_env, VERIFY_ID_ENV: verify_id})
    timeout, source = resolve_limit(getattr(args, "timeout", None), exec_cmd, last_duration(root, cmd))
    print(f"[plan_engine] Running verifier: {exec_cmd}", flush=True)
    print(f"[plan_engine] Time limit: {f'{timeout:g} s' if timeout else 'none'} (from {source})", flush=True)
    before = _run_dirs(root)
    started = time.monotonic()
    rc, output = _stream_verifier_process(exec_cmd, root, run_env, timeout, source)
    seconds = time.monotonic() - started
    if rc == 124:
        _mark_orphaned_runs_timeout(root, before, verify_id)
    run = _consume_run_state(root, before, verify_id)
    if rc == 0 and run.get("status") in _BAD_RUN_STATUSES:
        rc = run.get("exit_code") or 1
    if rc == 0:
        record_duration(root, cmd, seconds)
    _record_baseline(root, cmd, rc, run, output)
    if slug:
        record_result(root, slug, index, cmd, rc, flaky_files(output, *run.get("outputs", [])))
    return rc


def _record_baseline(root: Path, cmd: str, rc: int, run: dict, output: str) -> None:
    """Store the exit code and the test totals in the workspace state."""
    logs = [o for o in run.get("outputs", []) if o]  # quiet runs only echo a summary; logs hold the result
    passed, failed = _sum_test_counts(logs)
    if not passed and not failed:  # a run log lacks what child processes print; the streamed output has it
        passed, failed = _parse_test_counts(output)
    fdir = get_frontier_dir(root)
    with ledger_lock(fdir / "state.json"):
        ws = load_json(fdir / "state.json", {})
        ws["verification_baseline"] = {
            "command": cmd, "last_exit_code": rc,
            "passed_tests": passed, "failed_tests": failed, "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if run:
            ws["verification_baseline"].update(run_id=run.get("id"), run_status=run.get("status"), run_stage=run.get("stage"))
        save_json(fdir / "state.json", ws)
