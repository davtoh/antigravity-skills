#!/usr/bin/env python3
"""Run-state ledger for long diagnose.py commands.

Each run writes `.diagnostics/runs/<id>/state.json` and `output.log`.
States: queued | running | done | error | timeout | killed.
"""

from __future__ import annotations

import calendar
import contextlib
import ctypes
import json
import os
import signal
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

STATES = ("queued", "running", "done", "error", "timeout", "killed")
SUMMARY_MAX_LINES = 15
DEFAULT_ORPHAN_AGE_S = 3600.0
VERIFY_ID_ENV = "FRONTIER_VERIFY_ID"  # set by `plan_engine.py verify`, which merges only the runs that carry its id
ACTIVE: "Run | None" = None  # run currently tracked by run_tracked; stages heartbeat through it


class _Killed(BaseException):
    """Raised from a SIGTERM handler so the run is recorded as killed."""


def runs_root(root: Path) -> Path:
    return Path(root) / ".diagnostics" / "runs"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z"


class Run:
    """One tracked command run backed by a state.json + output.log pair."""

    def __init__(self, root: Path, command: str) -> None:
        self.id = time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:6]
        self.dir = runs_root(root) / self.id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.dir / "output.log"
        self.log_path.touch()
        self.state: dict[str, Any] = {
            "id": self.id, "command": command, "status": "queued", "started_at": _now(),
            "last_progress_at": _now(), "stage": "queued", "exit_code": None, "pid": os.getpid(),
        }
        if verify_id := os.getenv(VERIFY_ID_ENV, ""):
            self.state["verify_id"] = verify_id
        self._lock = threading.Lock()
        self.out_fd: int | None = None  # caller's original stdout fd while quiet mode redirects fd 1
        self._write()

    def _write(self) -> None:
        tmp = self.dir / "state.json.tmp"
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        os.replace(tmp, self.dir / "state.json")

    def update(self, status: str | None = None, stage: str | None = None, exit_code: int | None = None) -> None:
        with self._lock:
            if status:
                self.state["status"] = status
            if stage:
                self.state["stage"] = stage
            if exit_code is not None:
                self.state["exit_code"] = exit_code
            self.state["last_progress_at"] = _now()
            self._write()

    def finish(self, status: str, exit_code: int) -> None:
        self.update(status=status, stage=status, exit_code=exit_code)


def read_state(run_dir: Path) -> dict[str, Any]:
    return json.loads((Path(run_dir) / "state.json").read_text(encoding="utf-8"))


def _write_state_atomic(run_dir: Path, state: dict[str, Any]) -> None:
    tmp = Path(run_dir) / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp, Path(run_dir) / "state.json")


def _is_pid_alive(pid: Any) -> bool:
    """Return True if process `pid` exists on the current host (Windows & POSIX)."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return kernel32.GetLastError() == 5  # ERROR_ACCESS_DENIED => alive
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _utc_age_seconds(ts: Any) -> float | None:
    """Return elapsed seconds since a UTC ISO-8601 `%Y-%m-%dT%H:%M:%SZ` timestamp, or None."""
    if not isinstance(ts, str) or not ts.endswith("Z"):
        return None
    try:
        return max(0.0, time.time() - calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")))
    except ValueError:
        return None


def _reap_if_orphan(run_dir: Path, state: dict[str, Any], stale_seconds: float = DEFAULT_ORPHAN_AGE_S) -> bool:
    """Mark a `running` run whose PID is dead (or legacy no-PID run past `stale_seconds`) as `killed`."""
    if state.get("status") != "running":
        return False
    pid = state.get("pid")
    if pid is not None:
        is_orphan = not _is_pid_alive(pid)
    else:
        age = _utc_age_seconds(state.get("last_progress_at") or state.get("started_at"))
        is_orphan = age is not None and age >= stale_seconds
    if not is_orphan:
        return False
    state.update(status="killed", stage="orphaned", exit_code=137, reaped=True, last_progress_at=_now())
    try:
        _write_state_atomic(run_dir, state)
    except OSError:
        return False
    return True


def list_runs(root: Path, reap_orphans: bool = True, stale_seconds: float = DEFAULT_ORPHAN_AGE_S) -> list[dict[str, Any]]:
    base = runs_root(root)
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.iterdir(), reverse=True):
        if not (d / "state.json").is_file():
            continue
        try:
            state = read_state(d)
        except (OSError, ValueError):
            continue  # corrupt or half-written state.json must not break `runs list`
        if isinstance(state, dict):
            if reap_orphans:
                _reap_if_orphan(d, state, stale_seconds=stale_seconds)
            out.append(state)
    return out


def tail_lines(path: Path, n: int) -> list[str]:
    if n <= 0 or not Path(path).is_file():
        return []
    return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()[-n:]


def format_summary(run: Run, log_lines: int = 10) -> str:
    """Return a summary of at most SUMMARY_MAX_LINES lines."""
    s = run.state
    head = [f"run {run.id}: {s['status']} (exit {s['exit_code']})", f"log: {run.log_path}"]
    room = SUMMARY_MAX_LINES - len(head)
    return "\n".join(tail_lines(run.log_path, min(log_lines, room)) + head)


class _Tee:
    def __init__(self, stream: Any, sink: Any) -> None:
        self.stream, self.sink = stream, sink

    def write(self, data: str) -> int:
        self.sink.write(data)
        self.sink.flush()
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


@contextlib.contextmanager
def _redirect_fds(sink: Any, run: "Run | None") -> Iterator[None]:
    """OS-level redirect of fd 1/2 to `sink`; expose the saved stdout fd on `run.out_fd`."""
    old_out, old_err = sys.stdout, sys.stderr
    old_out.flush()
    old_err.flush()
    saved = (os.dup(1), os.dup(2))
    os.dup2(sink.fileno(), 1)
    os.dup2(sink.fileno(), 2)
    sys.stdout, sys.stderr = sink, sink
    if run is not None:
        run.out_fd = saved[0]
    try:
        yield
    finally:
        sink.flush()
        if run is not None:
            run.out_fd = None
        os.dup2(saved[0], 1)
        os.dup2(saved[1], 2)
        os.close(saved[0])
        os.close(saved[1])
        sys.stdout, sys.stderr = old_out, old_err


@contextlib.contextmanager
def _capture(log_path: Path, quiet: bool, run: "Run | None" = None) -> Iterator[None]:
    """quiet: OS-level redirect of fd 1/2 to the log. Otherwise tee Python streams."""
    old_out, old_err = sys.stdout, sys.stderr
    with open(log_path, "a", encoding="utf-8", errors="replace") as sink:
        if quiet:
            with _redirect_fds(sink, run):
                yield
            return
        sys.stdout, sys.stderr = _Tee(old_out, sink), _Tee(old_err, sink)
        try:
            yield
        finally:
            sys.stdout, sys.stderr = old_out, old_err


def _install_sigterm() -> Any:
    if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGTERM"):
        def _on_term(signum: int, frame: Any) -> None:
            raise _Killed()
        return signal.signal(signal.SIGTERM, _on_term)
    return None


def _record_timeout_trace(root: Path, run: Run, timeout: float | None = None) -> None:
    """Persist timed-out tracked runs into `.diagnostics/trace_catalog.json` for retro discovery."""
    try:
        import trace_recorder

        exc = TimeoutError(f"Tracked command '{run.state.get('command')}' timed out" + (f" after {timeout}s" if timeout else ""))
        ctx = {"run_id": run.id, "command": run.state.get("command"), "log": str(run.log_path), "exit_code": 124}
        trace_recorder.record_exception(exc, context=ctx, workspace_root=root)
    except Exception:
        pass


def _start_timer(root: Path, run: Run, timeout: float | None) -> threading.Timer | None:
    if not timeout:
        return None
    def _expire() -> None:
        run.finish("timeout", 124)
        _record_timeout_trace(root, run, timeout)
        fd = run.out_fd if run.out_fd is not None else 1  # caller's stdout, even under quiet
        try:
            os.write(fd, (format_summary(run) + "\n").encode("utf-8", "replace"))
        except OSError:
            pass
        os._exit(124)
    timer = threading.Timer(timeout, _expire)
    timer.daemon = True
    timer.start()
    return timer


def _execute(fn: Callable[[Run], int], run: Run) -> tuple[int, str]:
    try:
        code = int(fn(run) or 0)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except (_Killed, KeyboardInterrupt):
        return 143, "killed"
    except Exception as exc:  # noqa: BLE001 - recorded in the log
        print(f"{type(exc).__name__}: {exc}")
        return 1, "error"
    return code, ("done" if code == 0 else ("timeout" if code == 124 else "error"))


def run_tracked(
    root: Path, command: str, fn: Callable[[Run], int], quiet: bool = False,
    timeout: float | None = None, summary_out: Any = None,
) -> int:
    """Run `fn(run)` under state tracking; return its exit code (124 on timeout)."""
    global ACTIVE
    run = Run(root, command)
    prior_active, ACTIVE = ACTIVE, run
    run.update(status="running", stage="running")
    timer = _start_timer(root, run, timeout)
    old_handler = _install_sigterm()
    try:
        with _capture(run.log_path, quiet, run):
            code, status = _execute(fn, run)
    finally:
        ACTIVE = prior_active
        if timer:
            timer.cancel()
        if old_handler is not None:
            signal.signal(signal.SIGTERM, old_handler)
    run.finish(status, code)
    if status == "timeout":
        _record_timeout_trace(root, run, timeout)
    if quiet:
        print(format_summary(run), file=summary_out or sys.stdout)
    return code
