# Ledger Export Contract (schema v1)

`.frontier/` is local and untracked. The tracked, portable copy lives in `.TODO/ledger/`, written by `scripts/plan_ledger_export.py`.

## Files

| File | Content |
| :--- | :--- |
| `.TODO/ledger/<slug>.json` | One plan: status, milestones, retrospectives, learn items |
| `.TODO/ledger/_global.json` | SPIKE specs and verdicts (folded proposals live only in `.TODO/archive/*.md`) |

`.TODO/ledger/` holds JSON only. `discover` and `plan-status` never list it as a plan.

## Plan document

```json
{"schema": 1, "slug": "...", "title": "...", "plan_path": ".TODO/x.md", "status": "completed",
 "parent": {"slug": "...", "milestone": 6},
 "milestones": {"slug#6": {"title": "...", "status": "completed", "total_tasks": 6, "completed_tasks": 6}},
 "retrospectives": {"slug#6": {"...retrospective fields minus stripped keys..."}},
 "learn": {"project": [], "skill": [], "tool_gaps": []}}
```

Keys are `slug#<n>`; identity is the key, never a commit SHA. When two machines write the same key, the later write wins (a normal git merge on a small file).

## Stripped (never exported)

- Timestamps: `timestamp`, `updated_at`, `created`, `closed`.
- Raw SHAs: `commit_sha`, `last_*sha`, and any `pending:` marker.
- Machine-local ids: `cid`.
- Absolute paths: any string value starting with `/`, `~`, or a drive letter (`C:\`).

## Determinism

`json.dumps(sort_keys=True, indent=2, ensure_ascii=False)`, LF newlines, one trailing newline. The writer compares bytes and skips the write when unchanged, so a no-op export produces no diff.

## Failure modes

Missing `.frontier/` data or malformed JSON: warn on stderr, skip that file, never raise.
