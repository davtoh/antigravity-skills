# Claude Code Adapter (system-diagnostics)

`SKILL.md` and `references/cli-reference.md` use Antigravity (Gemini) vocabulary and the monorepo path `python skills/system-diagnostics/scripts/diagnose.py`. The engine itself is platform-neutral. Under Claude Code translate with this table. Gemini runs never need to read this file.

## Command and path mapping

| In the docs | Under Claude Code |
| :--- | :--- |
| `python skills/system-diagnostics/scripts/diagnose.py <args>` | `sh "<skill_dir>/scripts/py.sh" "<skill_dir>/scripts/diagnose.py" <args>` (Windows PowerShell: `& "<skill_dir>/scripts/py.cmd" ...`). `<skill_dir>` is the folder holding `SKILL.md`: `.claude/skills/system-diagnostics/`, `~/.claude/skills/system-diagnostics/` or `skills/system-diagnostics/` |
| `<appDataDir>/brain` (Antigravity sessions) | Claude Code sessions live in `~/.claude/projects/`; pass `transcript-audit --vendor claude` (or leave `--vendor auto`). Never copy transcripts into the workspace |
| `run_command`, `view_file`, `read_file`, `edit_file`, `invoke_subagent`, `ask_question`, `exit_plan_mode` (tool names in audited transcripts) | Parsed on purpose: the auditor maps them to the Claude tools `Bash`, `Read`, `Edit`, `Agent`, `AskUserQuestion`, `ExitPlanMode`. Do not "fix" them |
| Long suites with `WaitMsBeforeAsync` | `Bash` `run_in_background: true`, then read the result on completion; never `sleep N; cat log` |
| `AGENTS.md` / `.agents/rules/` | `CLAUDE.md` (a one-line `@AGENTS.md` import keeps one source of truth) |

## Shared conventions for all four skills (canonical copy)

Sibling skills point here instead of repeating this; a packaged skill carries it as `references/claude-adapter-shared.md`.

- **Python interpreter**: bare `python` is Python 2 on some older macOS and `python3` may be the Microsoft Store stub on Windows. Use the skill's launcher (`py.sh` / `py.cmd`), which checks `$VIRTUAL_ENV`, then `python3`, `python`, `py -3` for Python 3.10+ (`py.cmd`: `py -3` before `python`). Both `system-diagnostics` launchers and the `frontier-architect` `py.sh` try `.venv` in the current folder first. Scripts that launch scripts already use `sys.executable`, so this only matters for the first command typed.
- **`<skill_dir>`**: the folder holding that skill's `SKILL.md` (`.claude/skills/<name>/`, `~/.claude/skills/<name>/` or `skills/<name>/`); never assume the repo sits at `./skills/`.
- **Shared engine lookup** (shims): `SYSTEM_DIAGNOSTICS_DIR`, the sibling folder, `.claude/skills/`, `~/.claude/skills/`, then legacy `~/.gemini/...`.
- **Tools**: `read_file`/`view_file` is `Read`, `edit_file` is `Edit` (never parallel edits to one file), a `research` subagent is `Agent` with `subagent_type: Explore`, `AGENTS.md` is `CLAUDE.md`.

## Where the engine looks for things

- Skill copies and shims search `SYSTEM_DIAGNOSTICS_DIR`, the sibling folder, `.claude/skills/`, `~/.claude/skills/`, then legacy `~/.gemini/config/skills/`.
- `package-skill` finds `/skill-creator` under the repo, `~/.claude/skills/` (including `synced/*/skill-creator`) or `~/.gemini/config/skills/`; without it a built-in zip fallback produces the same `.skill` layout.
- Probes: workspace `.diagnostics/probes`, bundled `probes/`, then the global `~/.claude/skills/system-diagnostics/probes` and legacy `~/.gemini/...` copy.
- Observation HUD, `brief` and `.diagnostics/` behave identically on both runtimes (loopback only, `FRONTIER_DEBUG_OBSERVATIONS=1`, never commit `.diagnostics/`).

## Context budget

Read `references/cli-reference.md` only for a flag you do not know, and `references/observations.md` only for the HUD or audit workflow. Do not open `tests/` or `evals/`.
