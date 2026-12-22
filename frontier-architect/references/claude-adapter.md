# Claude Code Adapter

This skill was authored in Antigravity (Gemini) vocabulary. When running under Claude Code (Sonnet, Opus or Ultra), translate every tool or path name below. The *behavior* of each gate is unchanged; only the mechanism differs.

## Tool mapping

| Antigravity term in these docs | Claude Code equivalent |
| :--- | :--- |
| `ask_question` | `AskUserQuestion` (2–4 structured questions, same turn; Zero-Dangling-Question Invariant still applies) |
| `run_command` / `WaitMsBeforeAsync` | `Bash`; for long suites use `run_in_background: true` and read the result on completion (no polling) |
| `manage_task kill` (daemon teardown) | `TaskStop` / kill the background `Bash` before ending the turn |
| `view_file` / `read_file` | `Read` (use `offset`/`limit`; locate with `Grep` first) |
| `edit_file` | `Edit` (never parallel edits to one file) |
| `research` subagent, `Model: 'flash'` | `Agent` with `subagent_type: Explore` (cheap, read-only fan-out); set `model: "haiku"` or `"sonnet"` when the task is pure search |
| `invoke_subagent` / `manage_subagents list` (spawn, then wait for the `SYSTEM_MESSAGE` result) | `Agent` (background); you are notified on completion, so never poll or start manual reads on an early wakeup |
| `useG1Credits` (Antigravity quota overflow) | No equivalent; ignore under Claude |
| Planning subagent | `Agent` with `subagent_type: Plan` |
| `enter_plan_mode` / `exit_plan_mode` | `EnterPlanMode` / `ExitPlanMode`. Still **never** call them on a `continue` of an existing plan |
| Plan artifact with `RequestFeedback: true` | Write `.TODO/<slug>.md` (the durable copy) and present it with `ExitPlanMode` or a short chat summary; skip the second `<appDataDir>/brain/...` copy |
| `<appDataDir>/brain/<conversation-id>/` (scratch, SPIKEs) | `.frontier/scratch/<slug>/` in the workspace (git-ignored by `plan_engine`) |
| `search_marketplace` | `ToolSearch` and the connected MCP list |
| `AGENTS.md` / `.agents/rules/` | `CLAUDE.md` (a one-line `@AGENTS.md` import keeps one source of truth) |
| "no interactive user" / `/goal` / subagent mode | Headless `claude -p`, `/loop`, cron or any subagent: state assumptions in 1–2 lines, keep destructive actions as proposals |
| `/boost`, `Opus`/`Neon` escalation | Switch tier per [`reasoning-harness.md`](./reasoning-harness.md#5-tier-escalation-which-model-tier-does-what) (`/model`) |
| Commit hint | `AGENTS.md` §5: `AskUserQuestion`, then `--commit <id> --trailer` |
| `regress-audit-recipe.md` vocabulary: `research` sweep, question tool, backlog | `Agent` `subagent_type: Explore`; `AskUserQuestion` (unattended: state as proposal); backlog is `.TODO/<slug>.md` registered with `plan_engine.py init .TODO/<slug>.md --backlog --verify "<cmd>"` |
| `TaskCreate` | Optional mirror of `plan_engine.py next` tasks for visibility; `plan_engine.py` stays the source of truth for status |

## Python interpreter and script paths

Run scripts with the bundled launcher: `sh "<skill_dir>/scripts/py.sh" "<skill_dir>/scripts/plan_engine.py" status` (Windows PowerShell: `& "<skill_dir>/scripts/py.cmd" ...`), wherever these docs write `python "<skill_dir>/scripts/..."`. `<skill_dir>` is the folder holding `SKILL.md` (`.claude/skills/frontier-architect/`, `~/.claude/skills/frontier-architect/` or `skills/frontier-architect/`). Interpreter probing, shim lookup and the other generic rows are in the shared adapter: `claude-adapter-shared.md` in this folder when packaged, otherwise `system-diagnostics/references/claude-adapter.md`.

## Context budget

Do not read `.TODO/` plans, `evals/` or `tests/` unless the task is about them. Use `plan_engine.py status` / `next` instead of opening a plan file.
