#!/bin/sh
# Launcher: run a script with the first Python 3.10+ found (CWD .venv, venv, VIRTUAL_ENV, python3, python, py -3, then Homebrew paths, which a non-login shell may leave off PATH).
# Usage: sh py.sh <script.py> [args...]   (Windows PowerShell: & "<skill_dir>/scripts/py.cmd" ...)
# Needs no Python to start, so it works where bare `python` is Python 2 or python3 is missing.
CHK="import sys; sys.exit(sys.version_info < (3, 10))"
for py_cand in "$PWD/.venv/bin/python" "$PWD/.venv/Scripts/python.exe" "$PWD/venv/bin/python" "$PWD/venv/Scripts/python.exe"; do
  if [ -x "$py_cand" ] && "$py_cand" -c "$CHK" >/dev/null 2>&1; then
    exec "$py_cand" "$@"
  fi
done
if [ -n "${VIRTUAL_ENV:-}" ]; then
  for py_cand in "$VIRTUAL_ENV/bin/python" "$VIRTUAL_ENV/Scripts/python.exe"; do
    if [ -x "$py_cand" ] && "$py_cand" -c "$CHK" >/dev/null 2>&1; then
      exec "$py_cand" "$@"
    fi
  done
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
echo "py.sh: no Python 3.10+ found (tried .venv, venv, VIRTUAL_ENV, python3, python, py -3, $PY_SH_FALLBACKS)" >&2
exit 127
