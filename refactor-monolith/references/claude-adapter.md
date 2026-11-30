# Claude Code Adapter (refactor-monolith)

`SKILL.md` and its references use Antigravity (Gemini) vocabulary. Under Claude Code (Sonnet, Opus, Ultra) translate with this table. Every gate (Turn Ceiling, Contract Snapshot, atomic slice, safe bailout, Reactive Turn-Yield) behaves the same; only the mechanism differs. Gemini runs never need to read this file.

## Tool mapping

| Antigravity term | Claude Code equivalent |
| :--- | :--- |
| `ask_question` | `AskUserQuestion` (2–4 structured questions in the same turn) |
| `/plan`, `/grill-me` | `EnterPlanMode` for the decomposition plan; `AskUserQuestion` for the grilling. Never enter plan mode on `/refactor-monolith continue`: read `.refactor/state.json` instead |
| `WaitMsBeforeAsync: 10000` (Sync Wait Optimization) | `Bash` with a `timeout` (fast slice tests finish in-turn); no equivalent argument is needed |
| `manage_task(action='status')` / `time.sleep` polling | Forbidden. Run long suites with `Bash` `run_in_background: true` and yield; you are re-invoked on completion (`Monitor` for streaming logs) |
| `read_file` / `view_file`, `edit_file` | `Read`, `Edit` (never parallel edits to one file) |
| `research` subagent | `Agent` with `subagent_type: Explore` |
| Turn Ceiling (`≤ 20–25` tool calls) | Same ceiling; checkpoint with `contract_snapshot.py state --checkpoint` and stop |
| `AGENTS.md` / `.agents/rules/` | `CLAUDE.md` (a one-line `@AGENTS.md` import keeps one source of truth) |

## Script paths and interpreter

- `<skill_dir>` is the folder holding `SKILL.md`: `.claude/skills/refactor-monolith/`, `~/.claude/skills/refactor-monolith/` or `skills/refactor-monolith/` in the monorepo.
- Wherever the docs or CLI hints write `python skills/refactor-monolith/scripts/<x>.py`, run `sh "<skill_dir>/scripts/py.sh" "<skill_dir>/scripts/<x>.py" ...` (Windows PowerShell: `& "<skill_dir>/scripts/py.cmd" ...`).
- The shims `css_inspector.py` and `surface_scanners.py`, and `auxiliary_tool_bridge.py`, find the shared engine through `SYSTEM_DIAGNOSTICS_DIR`, the sibling `../system-diagnostics`, then `~/.claude/skills/`, `.claude/skills/` and the legacy `~/.gemini/...`.
- State lives in `.refactor/` (`state.json`, `plan.md`, `baseline.json`); commit it only if the user wants the campaign shared.
- Quote zsh globs; no sleep-waits.

## Context budget

Read `references/language-playbooks.md` only for the language being decomposed and `references/cli-reference.md` only for an exact flag. Do not open `evals/` or `tests/`.
