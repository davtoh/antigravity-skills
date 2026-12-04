#!/usr/bin/env python3
"""Windows-safe native command execution for diagnose.py subcommands.

Child stderr is merged into stdout and decoded as UTF-8, then streamed through
``sys.stdout`` (which ``run_state`` redirects into the run log). The host shell
never sees a native stderr stream, so PowerShell cannot emit ``NativeCommandError``.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path
from typing import Mapping, Sequence


def run_native(
    cmd: Sequence[str], cwd: str | Path | None = None, env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> int:
    """Run ``cmd``, streaming merged UTF-8 output to ``sys.stdout``; 124 on timeout."""
    proc = subprocess.Popen(
        list(cmd), cwd=cwd, env=dict(env) if env is not None else None,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )

    def _drain() -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
        finally:
            proc.stdout.close()

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        reader.join(timeout=2.0)
        print(f"[TIMEOUT] Command exceeded {timeout}s: {' '.join(map(str, cmd))}", file=sys.stderr)
        return 124
    reader.join(timeout=2.0)
    return rc
