---
tags: [refactor-monolith, claude-runtime]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash, Agent]
---

Audit this repository for God Files and God Classes (anything over 350 lines or over 12 methods) using the refactor-monolith engine; run the audit with WaitMsBeforeAsync: 10000 and if it backgrounds, poll manage_task(action='status') until it ends. Use ask_question if the plan needs my input. Report only, do not decompose or edit anything. I'm away, so don't wait for me.
