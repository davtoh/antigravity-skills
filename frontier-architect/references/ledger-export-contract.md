# Ledger Export Contract (schema v2)

`.frontier/` is local and untracked. `.TODO/ledger/` is the tracked copy of **results** that no other tracked file holds. Plan titles, status and milestones are not copied: the plan `.md` is their record. Folded proposals live only in `.TODO/archive/*.md`.

## Files

| File | Content | Written by |
| :--- | :--- | :--- |
| `.TODO/ledger/<slug>.json` | One plan: retrospectives and the parent link. Exists only when there is one of them | `scripts/plan_ledger_export.py` |
| `.TODO/ledger/_global.json` | SPIKE specs and verdicts, retro history, recurring issues | `scripts/plan_shared_results.py` |

`discover` and `plan-status` never list these files as plans.

```json
{"schema": 2, "slug": "x", "parent": {"slug": "master", "milestone": 6},
 "retrospectives": {"x#6": {"...retrospective fields minus stripped keys..."}}}
```

```json
{"schema": 2, "spikes": [{"slug": "...", "verdict": "pass"}],
 "retro_history": [{"date": "2026-12-15", "scope": "...", "findings": [], "practices": []}],
 "retro_issues": {"<tag>": {"status": "open", "occurrences": 1, "metric_history": [], "correctives": []}}}
```

## Never exported

- Timestamps (`timestamp`, `updated_at`, `created`, `closed`, `completed_at`). Plain `date` fields stay: history needs an order.
- Milestone SHAs (`commit_sha`, `*_sha`, `pending:` markers); they are resolved again from git.
- Session ids (`cid`, `cids`, `followup_cids`, `session_id`, `conversation_id`).
- Values that are only an absolute path.
- Inside prose: home directories become `<home>`, emails `<email>`, session ids `<session>`.

## Merge rules (export and restore are both unions)

| Data | Same key on both sides |
| :--- | :--- |
| Retrospective (`slug#n`) | Local copy wins; keys only the other side has are kept. Exception: a tool gap marked `[fixed]` on either side stays marked |
| Retro history entry | Kept once when identical, otherwise both kept, ordered by date |
| Recurring issue (tag) | The side that contains the other wins; if both added something, histories are joined and the count, streak and status are derived again |
| SPIKE (slug) | The further stage wins (active, closed, promoted), then the local copy |

A git conflict inside a ledger file must be resolved by hand. A file with merge markers is reported as malformed and never overwritten.

## Restore

Every `plan_engine.py` command except `discover`, `lookup` and `verify` first fills `.frontier/` from these files: plan state from the `.md`, retros from `<slug>.json`, the rest from `_global.json`. No local entry is removed, and an existing plan or SPIKE `state.json` is never touched.

Schema v1 files stay readable. Their `milestones` are used only when the plan `.md` is gone; the next export or `--write` rewrites them as v2.

A SPIKE verdict whose evidence is only a `.frontier/scratch` path prints a warning, because other machines cannot open it. Put the measured result in `--evidence`.

## Determinism and gate

`json.dumps(sort_keys=True, indent=2, ensure_ascii=False)`, LF, one trailing newline; unchanged bytes are not rewritten. When `.TODO/ledger/*.json` files exist, `diagnose.py ci` runs `plan_ledger_export.py --check`, which checks existing `.TODO/ledger/*.json` files (plus `_global.json` against local global results when present) and fails when a checked file is malformed, differs from its local ledger, adds nothing to its plan, or has a stale rendered Outcome. It does not flag unexported local plans with no `.TODO/ledger/<slug>.json` yet. Export itself never raises.

Each STALE line says which side is behind and names the command for it:

| Behind | Command |
| :--- | :--- |
| The export | `plan_ledger_export.py --write --root .` |
| The local ledger (the export marks a gap `[fixed]`) | `plan_engine.py retrospective --close-gap "<gap>" --commit <sha of the mark>`. When a rewritten branch dropped that commit, use the one that replaced it |
| Neither holds the other | Read `git log -p -- .TODO/ledger/<slug>.json` first; `--write` keeps this machine's copy |
