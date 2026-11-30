---
tags: [app-debugger, claude-runtime]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash, Agent]
---

Debug the live tab only, headless is not an option: the model filter dropdown on the dashboard resets to the first item after every selection and logs a console error. The app is a Vite + React project in this folder. Reproduce it first and give me the symptom-to-cause matrix. Do not change code yet.
