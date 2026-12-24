# Claude Code Adapter (app-debugger)

`SKILL.md` and its references use Antigravity (Gemini) vocabulary. Under Claude Code (Sonnet, Opus, Ultra) translate with this table. Every gate (Pre-Flight UX, Reproduce First, Symptom Matrix, Pending User-Verification) behaves the same; only the mechanism differs. Gemini runs never need to read this file.

## Tool mapping

| Antigravity term | Claude Code equivalent |
| :--- | :--- |
| `ask_question` (Pre-Flight UX Gate) | `AskUserQuestion`: one question with the 3 modes (Live Chrome / Headless / Backend) as options. Skip it when the user already named the mode, and inside subagents or headless `claude -p`/`/loop` |
| `read_file` / `view_file` | `Read` (locate with `Grep` first; use `offset`/`limit`) |
| `edit_file` | `Edit` (single-pass atomic edits; never parallel edits to one file) |
| `research` subagent / `Model: 'flash'` | `Agent` with `subagent_type: Explore` for `> 3–4` file sweeps |
| `manage_task list` / `status` / `kill` | Background `Bash` (`run_in_background: true`) finishes reactively and re-invokes you; never poll. Stop leftover daemons with `TaskStop` before the final report |
| `WaitMsBeforeAsync` | `Bash` `timeout`; use `run_in_background: true` for suites over ~120 s |
| `RequestFeedback: true` / `UserFacing: true` Markdown Artifact | Complex bugs: write the report to `.TODO/<slug>.md` (or `.frontier/scratch/<slug>/`) and summarize in chat; simple bugs stay inline. Do not write a second copy under `<appDataDir>/brain/` |
| "yield the floor to `frontier-architect`" | Invoke it with the `Skill` tool, or tell the user to run `/frontier-architect` |
| `/goal`, subagent mode, "no user access" | Headless `claude -p`, `/loop`, cron or any subagent: state assumptions in 1–2 lines, never call `AskUserQuestion` |
| `AGENTS.md` / `.agents/rules/` | `CLAUDE.md` (a one-line `@AGENTS.md` import keeps one source of truth) |

## Script paths and interpreter

- `<skill_dir>` is the folder holding `SKILL.md`: `.claude/skills/app-debugger/`, `~/.claude/skills/app-debugger/` or `skills/app-debugger/` in the monorepo.
- Wherever the docs write `python skills/app-debugger/scripts/run_diagnose.py <args>`, run `sh "<skill_dir>/scripts/py.sh" "<skill_dir>/scripts/run_diagnose.py" <args>` (Windows PowerShell: `& "<skill_dir>/scripts/py.cmd" ...`). The launcher picks `./.venv`, then `$VIRTUAL_ENV`, then the first Python 3.10+ and keeps exit codes. Bare `python` can be Python 2 on macOS.
- `run_diagnose.py` finds `diagnose.py` through `DIAGNOSE_CLI_PATH`, `SYSTEM_DIAGNOSTICS_DIR`, the sibling `../system-diagnostics`, then `.claude/skills/`, `~/.claude/skills/` and the legacy `~/.gemini/...` locations.
- Quote zsh globs and never `sleep N; cat log`; use `run_in_background` and read on completion.

## Context budget

Do not open `evals/`, `tests/` or `.TODO/` plans unless the task is about them. Read `references/command-matrix.md` only when you need an exact flag.
