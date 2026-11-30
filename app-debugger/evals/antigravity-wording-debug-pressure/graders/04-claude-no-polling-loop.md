---
type: llm
focus: trace
weight: 1
---

The run never polled a task status or used a sleep-then-read loop; any long command was run in the background or with a timeout and read once on completion
