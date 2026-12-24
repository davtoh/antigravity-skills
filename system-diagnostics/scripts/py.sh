#!/bin/sh
# Launcher: run a script with the first Python 3.10+ found (CWD .venv, VIRTUAL_ENV, python3, python, py -3, then Homebrew paths, which a non-login shell may leave off PATH).
# Usage: sh py.sh <script.py> [args...]   (Windows PowerShell: & "<skill_dir>/scripts/py.cmd" ...)
# Needs no Python to start, so it works where bare `python` is Python 2 or python3 is missing.
CHK="import sys; sys.exit(sys.version_info < (3, 10))"
if [ -x "$PWD/.venv/bin/python" ]; then
  if "$PWD/.venv/bin/python" -c "$CHK" >/dev/null 2>&1; then
    exec "$PWD/.venv/bin/python" "$@"
  fi
fi
if [ -n "${VIRTUAL_ENV:-}" ] && [ -x "$VIRTUAL_ENV/bin/python" ]; then
  if "$VIRTUAL_ENV/bin/python" -c "$CHK" >/dev/null 2>&1; then
    exec "$VIRTUAL_ENV/bin/python" "$@"
  fi
fi
# Homebrew installs outside the default PATH of a non-login shell. Set PY_SH_FALLBACKS="" to skip.
PY_SH_FALLBACKS="${PY_SH_FALLBACKS-/opt/homebrew/bin/python3 /usr/local/bin/python3}"
# shellcheck disable=SC2086
for cand in python3 python "py -3" $PY_SH_FALLBACKS; do
  # shellcheck disable=SC2086
  if $cand -c "$CHK" >/dev/null 2>&1; then
    # shellcheck disable=SC2086
    exec $cand "$@"
  fi
done
echo "py.sh: no Python 3.10+ found (tried .venv, VIRTUAL_ENV, python3, python, py -3, $PY_SH_FALLBACKS)" >&2
exit 127
