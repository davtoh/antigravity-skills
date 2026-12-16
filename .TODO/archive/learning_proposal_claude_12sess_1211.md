# Learning Proposal: Claude retrospective, 12 sessions (2026-12-10 to 2026-12-11)

Scope: 12 Claude Code sessions on branch `feature/skill-normalizations-strengthening-4`, all `claude-sonnet-5-5`, 20 to 88 steps, 0 to 2 audit failures each. Sources: `transcript-audit` (table and `--json`), `retro-history trend` and `issues`, the telemetry sweep, `git log` on the skills. Evidence below is audit step numbers. No session `.jsonl` was read.

**Proposal only. Nothing in skills, rules, `AGENTS.md`, `CLAUDE.md` or the repo has been edited.**

## 1. Chronology and Prior-Retro Closure Audit

| Order | Session | Role | Steps | Fails | Result |
| :-- | :-- | :-- | --: | --: | :-- |
| 1 | c7724fdb | `regress-audit` | 38 | 0 (4 masked) | commit `33581f2` |
| 2 | c387762f | `audit` | 20 | 0 | no commit hint (see F5) |
| 3 | f89fd0da | continue master roadmap | 21 | 2 | M1, commit `9cae7b6` |
| 4 | db8e6677 | continue | 38 | 2 (2 masked) | M2, commit `dc8ec4f` |
| 5 | 2c692728 | continue | 88 | 1 (2 masked) | M3, commit `01ed7a1` |
| 6 | 4c21876b | continue (3 subagents) | 39 | 1 (4 masked) | M4, commit `cd2b4a8` |
| 7 | b642d543 | continue | 16 | 0 | M5 |
| 8 | 6c5ac7f8 | continue | 33 | 1 | M5/M6, commit `ee44d36` |
| 9 | a1915728 | continue `step_6` | 51 | 2 | commit `6538832` |
| 10 | aa22f684 | continue ledger plan | 28 | 0 (1 masked) | M1 |
| 11 | d9b30d7e | continue ledger plan | 26 | 0 (1 masked) | M2 |
| 12 | 448982bc | continue ledger plan | 24 | 0 | M3, commit `e2b4f76` |

Averages for the 12: about 35 steps and under 1 failure. The milestone and commit column is inferred from session order, plan names and `git log` dates, not read from the transcripts (UNVERIFIED mapping). They are healthy sessions: one milestone per session, a commit for each, and no user corrections or rejections. The audit reports zero `user_corrections`, `user_rejected`, `repeated_reads`, `reads_while_pending` or `subagent_overlap_reads`.

| Prior defect (retro-history) | This batch | Status |
| :-- | :-- | :-- |
| `commit-hint-not-echoed` (3x) | `commit_hint_echoed` is true in 11 of 12 sessions. The exception is c387762f (F5). | **Fixed** (Verified by the audit flag). One open item, UNVERIFIED. |
| `hook-heredoc-false-positive` (2x) | 3 sessions logged a `PreToolUse:Bash hook error` on a heredoc command (2c692728 s16, 4c21876b s30, a1915728 s104). I replayed 12 heredoc variants through the current hook and none blocked. | **Cause UNVERIFIED** (F2). Not a confirmed recurrence. |
| `piped-verifier` (2x) | The audit shows 15 masked commands in 7 sessions. | **Recurring as a signal, mostly a detector false positive** (F1). |

## 2. Root-Cause Matrix and Token-Waste Ledger

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| F1 | `masked_failure` fires on any `\| head/tail` whose output contains FAIL/ERROR text. That includes `grep -E "FAIL\|ERROR" log \| head`, `sed -n` and `cat` of log files, which have no verifier exit code to hide. Of the 15 masked commands, the listed samples are mostly log reads (c7724fdb s61 and s74, 4c21876b s34, s45 and s47, a1915728 s53, d9b30d7e s27). Possible real piped runs: c7724fdb s72, db8e6677 s36, 4c21876b s24 (command text truncated, UNVERIFIED). | **Tooling false positive** | audit steps listed | P1: in `_result_markers`, skip commands whose first pipe stage is `grep`, `rg`, `sed`, `cat`, `ls`, `echo` or `printf`, and require a verifier match. Reuse the hook's `VERIFIER` and `NON_RUNNERS` so the two cannot drift. Add a unit test. |
| F2 | Three heredoc commands reported as `cmd_fail` with a Rule 12 hook error. Replaying 12 heredoc variants through `block_piped_verifiers.violates` returned False for all. I could not see the full commands because the audit truncates them at about 80 characters. A real verifier piped to `tail`, chained after the heredoc, would be a correct block. Separately, `$'...\'...'` (ANSI-C quoting) is not understood by the hook's quote tracker; my own probe was blocked for this reason in this session. | **UNVERIFIED**: tooling false positive of the audit's labelling, or a correct deny | c387762f n/a; 2c692728 s16; 4c21876b s30; a1915728 s104 | P2: label hook denials `hook_block` in the audit instead of `cmd_fail` and keep the whole command in `failure_samples`. This also gives a Verified answer next time. Add an ANSI-C quote case to the hook tests, or document the limit in the hook docstring. |
| F3 | A multi-word command stored in a shell variable (`$P`, `$R`) fails under zsh with "no such file or directory". It happened again in this session, and `LEARN_QUEUE` already has it as an unresolved candidate. | **Agent mistake** (recurring) | LEARN_QUEUE; this session | P3: promote to `AGENTS.md` Rule 8 (zsh): use a shell function, not a variable holding a command. See §3. |
| F4 | Guessed or stale paths. f89fd0da s5: `ls .TODO/step_1_safety_net_and_baselines.md` (the plan had already moved). a1915728 s38: unquoted glob `ci_*.py` hit zsh `no matches found`. db8e6677 s27: lowercase `bash` tool name. db8e6677 s51: `sleep 60; tail` was blocked by the harness (Rule 9). | **Agent mistake** | audit steps listed | No new rule. Rules 8, 9 and "never guess paths" already cover these. Count them in `retro-history record` as `guessed-path` and `zsh-glob`. |
| F5 | c387762f (`audit`) had 1 file edit with no commit-hint block. A plan or proposal write in an audit session may not need a hint. | **UNVERIFIED** (possible tooling false positive) | audit FLAG | P4: skip the flag when the only edits are under `.TODO/` or `.frontier/`. Confirm with `git log` first. |
| F6 | 2c692728 took 88 steps and 11.5M cache-read tokens for M3 ("structural token cuts"). 4c21876b took 8.0M and a1915728 6.0M. | **Agent mistake** (granularity) | audit tokens | Plan granularity: M3 sits at the top of the 40 to 90 step range. Cap the next structural milestone at about 60 steps, or split it at registration. Informational only. |

Effective work: 11 milestones or hygiene units landed with commits in 2 days. Waste: 0 repeated reads, 0 overlapping subagent reads, 1 blocked sleep-wait, 0 verifier timeouts, 0 user corrections.

## 3. Learning Scaffold and Unsolicited Runtime Telemetry Sweep

- `LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md` do not exist at the repo root. The queue is `.frontier/LEARN_QUEUE.md`. It has 1 unresolved project candidate (the zsh variable one, F3), 0 skill and tooling candidates, 2 gaps (commit-hint trailer order test; the generated-block ci gate), and 0 escalations.
- Rules file size: `AGENTS.md` is 9,543 bytes and `CLAUDE.md` is 11 bytes (the `@AGENTS.md` import). That is under the 24,000-byte cap, so a one-line addition is safe.
- `diagnose.py traces`: 0 events, 0 crashes. `diagnose.py observations list`: none active. `diagnose.py runs list`: no `timeout` or `exit=124` runs and no orphaned `running` runs. 5 recent `ci` runs ended with `exit=1`. Each was followed by a passing run (the same 12-11 sessions), so this is the normal red-then-green loop. The causes were not inspected: UNVERIFIED.
- `diagnose.py scan`: 1 active defect, `DEFECT-001` HIGH `UNSAFE_EVAL_EXEC` at `system-diagnostics/tests/test_connector_bridge_templates.py:36`, classed architectural. It has not been triaged in this batch. Candidate action: review it and dismiss it or resolve it deliberately (`diagnose.py dismiss-defect` or `resolve-defect`).
- `git status -s`: clean, so there are no uncommitted fixes. The regress-audit nudge condition is false because there is no `skills/` subfolder in this repo, and the repo root is the skills directory. No nudge is printed.

## 4. Plan Granularity and Signal Probes

- Milestones: the master roadmap ran 6 milestones, one per session, and `step_6` and the ledger plan were 1 and 3 milestones. All completed. Step counts of 16 to 51 are inside or below the 40 to 90 ideal, except F6.
- Probes: 0 `CORRECTION` (no `user_corrections`), 0 `TIMEOUT`, 0 `CDP --live` failures, 0 debug sessions (so no unlogged `/app-debugger` sessions), and no retrospective-integrity warning in the audit output.
- `has_commit_hint:false` on file-editing sessions: only c387762f (F5).

## 5. Proposed diffs (one decision each)

1. **P1 (recommended).** `system-diagnostics/scripts/transcript_claude.py`: do not mark `masked_failure` for log reads. Add a test. This reduces the false "fails is a floor" notes that appeared in 7 of 12 sessions.
2. **P2 (recommended).** `transcript_claude_checks.py` / `transcript_cues.py`: tag hook denials as `hook_block` and keep the full command. Add an ANSI-C quote case to the hook tests.
3. **P3.** `AGENTS.md` Rule 8: append "Never keep a multi-word command in a shell variable (`$P`); zsh does not split it. Use a function or call the launcher inline." Then clear the item from `LEARN_QUEUE`.
4. **P4.** Skip the missing-commit-hint flag for edits confined to `.TODO/` and `.frontier/`, after checking c387762f.
5. **P5.** Triage `DEFECT-001` (resolve or dismiss with a reason).
6. **Coverage and Recipe-Evolution question.** The automated checks missed one thing that matters here: hook denials look like command failures. P2 captures it. Do you want a permanent check in `retrospective-recipe.md` §3 Part 4 ("list every `hook_block` with its full command")?

Record after decisions:
`plan_engine.py retro-history record --date 2026-12-11 --scope claude_12sess_1211 --cids c7724fdb c387762f f89fd0da db8e6677 2c692728 4c21876b b642d543 6c5ac7f8 a1915728 aa22f684 d9b30d7e 448982bc --findings masked-failure-false-positive hook-block-mislabelled zsh-var-command guessed-path --root .`
then `plan_engine.py retro-history corrective --tag <tag> --action "<desc>" --root .` for each applied fix.

## 6. Verified / Not verified

- **Verified:** audit table and JSON for all 12 sessions; hook replay on 12 heredoc variants (all passed); the masked-failure logic in `transcript_claude.py:117`; telemetry outputs; `AGENTS.md` size.
- **Not verified:** the full commands behind the three hook errors (F2); whether c387762f needed a hint (F5); why the 5 `ci` runs exited 1; the real-vs-log split of the masked commands (the audit truncates the command text).
- **Risks:** P1 narrows a detector, so it needs a test that a real `unittest | tail` is still flagged.

## 7. Outcome (applied 2026-12-11)

- **P1 applied.** The re-audit of the same 12 sessions shows 1 masked note (c7724fdb) instead of 15 commands in 7 sessions.
- **P2 applied.** Hook denials are now `hook_block` notes with the command, and they are not counted in fails. The ANSI-C quote case is fixed in the hook and covered by a test. Classification: 4c21876b s30 is a **correct deny** (a `python3 -m unittest ... | tail -2` run). 2c692728 s16 and a1915728 s104 are heredoc plan writes; the 400-character cap cuts the command text before any verifier, so these stay **UNVERIFIED**.
- **P3 applied** (AGENTS.md Rule 8). **P4 applied** (Claude rows now set `plan_only_edits`); c387762f's edit target stays UNVERIFIED, so its flag may remain if the edit was outside `.TODO/` and `.frontier/`. **P5 applied** (DEFECT-001 dismissed with a reason). **Recipe line added.**
- Verified: `diagnose.py ci --root . --fast` passes 7/7 after `arch_block.py --write`; `diagnose.py audit` on the 4 touched scripts passes (ruff and mypy skipped, not installed).
