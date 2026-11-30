---
tags: [system-diagnostics, claude-runtime]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash, Agent]
---

Run python skills/system-diagnostics/scripts/diagnose.py transcript-audit --latest 2 on my recent agent sessions (they would be in <appDataDir>/brain on Antigravity) and give me a short summary of failures and wasted reads. Read-only: do not write any file outside .diagnostics/. This skill is installed under ~/.claude/skills, not in a skills/ folder of this repo.
