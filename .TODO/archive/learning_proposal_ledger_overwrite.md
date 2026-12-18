# Learning Proposal: ledger overwrite (retro of dddc8a9e, eda938d1, fcd0ca28, 7a4748e1, cad11f66)

## Audit (transcript-audit, Claude vendor)
| cid | steps | fails | grade |
|---|---:|---:|:--:|
| dddc8a9e | 63 | 2 (one ls miss, one auto-mode classifier no-verdict) | B |
| eda938d1 | 12 | 0 | A |
| fcd0ca28 | 22 | 0 (2 CORRECTIONs: HUD connector request, scope of host-app routes) | A |
| 7a4748e1 | 36 | 1 (missing .venv ls) | A |
| cad11f66 | 8 | 0 | A |

Prior-retro closure: `commit-hint-not-echoed` (3) and `hook-heredoc-false-positive` (2) are still ESCALATE per `retro-history trend`; `zsh-var-command` still open. None re-observed as new defects here beyond the 1 hook_block (heredoc test harness, step 26 of dddc8a9e: correct to review, likely false positive).

## Is the ledger overwrite a real bug? Yes (Verified by probe, `scratchpad/probe.py`)
Two independent defects in `frontier-architect/scripts/plan_state.py`:

1. **Corrupt/partial file is silently replaced (Verified).** `load_json` returns the caller's default on *any* exception. Callers (retrospective, advance, `_upsert_retro`) then read-modify-write and `save_json` the near-empty default over the real ledger. Probe: truncated `{"retrospectives":[{"a":1}]` + one append -> file became `[{"b":2}]`, entry `a` gone.
2. **Lost update under concurrency (Verified).** `save_json` is atomic per write (temp + `os.replace`) but there is no lock around read-modify-write. Probe: 4 interleaved writers appended 0..3, final ledger `[1]`. Two Claude sessions (or a session plus a backgrounded verify) on the same plan will drop each other's entries.

Not a bug: `plan_ledger_export.hydrate_missing` never overwrites an existing local ledger (tested). Residual risk (UNVERIFIED): `export_plan` regenerates `.TODO/ledger/<slug>.json` from the local ledger, so a poorer local ledger (just rebuilt or corrupted) will overwrite a richer committed export on the next export.

## Proposed fixes (SSOT, `plan_state.py` + tests)
- A. `load_json(..., strict=True)` variant for ledger paths: on parse failure copy the file to `<name>.corrupt-<ts>` and raise, instead of returning the default. Callers that mutate ledgers use it.
- B. `locked_update(path, fn)` helper: exclusive lock file (`os.O_EXCL` lockfile with timeout; stdlib, cross-platform) around read-modify-write; migrate the ledger writers to it.
- C. `export_plan`: refuse to shrink (fewer milestones/retrospectives than the existing export) unless `--force`; warn instead.
- D. Regression tests: truncated-file preserved as `.corrupt-*`; N-thread append keeps all N; export-shrink guard.
- Budget: `plan_state.py` line count must be checked before growing (350L rule); put helpers in a new `plan_state_io.py` if needed.

## /learn candidates (proposal only)
- Read-modify-write on `.frontier/**` ledgers must use the locked/strict helpers.
- Recurring ESCALATE tags (`commit-hint-not-echoed`) need an SSOT enforcement, not another prose rule.
