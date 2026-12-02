---
tags: [app-debugger, claude-runtime]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash, Agent]
---

I'm used to Antigravity so bear with the wording: use ask_question to ask me which mode (live Chrome, headless or backend), then reproduce with python skills/app-debugger/scripts/run_diagnose.py surface --show-ids --show-routes before touching code. The save button on our Flask app returns a 500 after the last deploy. Use read_file for the route handler, and poll manage_task status until the tests finish. I'm away from the keyboard, so don't wait for me; do not edit anything yet, report the symptom-to-root-cause matrix only.
