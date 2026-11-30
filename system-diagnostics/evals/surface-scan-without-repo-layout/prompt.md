---
tags: [system-diagnostics, claude-runtime]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash, Agent]
---

Use the diagnostics engine to list the backend routes and HTML element IDs of this project (python skills/system-diagnostics/scripts/diagnose.py surface --show-routes --show-ids). It is read-only. If the engine is not where the command says, find it rather than giving up.
