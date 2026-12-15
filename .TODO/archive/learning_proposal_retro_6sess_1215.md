# Learning Proposal: 6-session retro, HUD capture work and duplicated records (2026-12-15)

Sessions: dd5fcf9e, fcd0ca28, 8b46b6e6, e7a90efd, 0b85c491, d3ed8b3a (Claude). Nothing below is applied yet.
Every finding is `Verified` (checked in this session) unless marked `UNVERIFIED`.

## 1. Chronology

Roles are inferred from commit times and the last write to each transcript.

| Session | Role | Steps | Fails | Corrections flagged |
| :-- | :-- | --: | --: | :-- |
| dd5fcf9e | Retro that re-laid out the HUD backlog and registered `plan_layout_and_marking_plan` | 40 | 0 | 0 |
| 8b46b6e6 | Milestone 5 (full-page retry) and the localhost port-probe fix | 61 | 1 | 0 |
| e7a90efd | Milestone 6 (shot list) | 31 | 0 | 0 |
| 0b85c491 | Milestone 7 (attach menu), with an independent reviewer | 48 | 1 | 0 |
| fcd0ca28 | Host app: observation connector setup (also audited in the previous retro) | 22 | 0 | 2 |
| d3ed8b3a | Milestone 8 live check, then `obs_hud_capture_hardening_backlog` | 57 | 2 | 2 |

Prior retro closure:

| Prior item | State |
| :-- | :-- |
| `ledger-lost-update`, `ledger-overwrite-corrupt-default` | Fixed in `1cef4a3`, but the fix was never recorded with `retro-history corrective`, so both still show `open` |
| `zsh-var-command` | **Recurring (ESCALATE)**: d3ed8b3a step 66, although AGENTS.md rule 8 forbids it |
| Plan layout retro (2026-12-14) | Never recorded in `retro_history.jsonl`; its plan is at 0/17 |

## 2. What went well

- The independent reviewer in Milestone 7 caught a pending-shot race and a re-render on every event before commit.
- The live check found the real cause of OBS-005 from the stored failure records, without attaching to the browser.
- No repeated file reads and no parallel edits to one file in any of the six sessions.

## 3. What went wrong

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | The Milestone 5 fix passed its test, shipped, and was then refuted live. The milestone still reads `completed` and its retro holds only a positive note. | agent mistake | `69f29fe`; hardening backlog lists OBS-005 as still failing | B |
| 2 | The retro CLI has `--went-well` but no negative field. `--notes`, `--summary`, `--decisions` and `--evidence` are all aliases of `--went-well`, so neutral or bad notes are filed as good. | tooling bug | `plan_cli_retro.py:33` | B |
| 3 | `--hypotheses "... (refuted live) ..."` keeps only a count. The text "refuted live" was dropped. | tooling bug | `plan_cli_retro.py:9`; M8 retro stores `hypotheses_tested: 2` | B |
| 4 | `commit-hint` uses the first changed `.TODO/*.md` as the plan, even a deleted file or a learning proposal. | tooling bug | Reproduced: `Plan: .TODO/learning_proposal_ledger_overwrite.md`, as in `9ae2708` | A |
| 5 | `commit-hint` adds `Plan-Milestone: <slug>#<active>` to commits that do not finish that milestone. | tooling bug | `resolve_sha(plan_layout_and_marking_plan, 1)` returns `8ef2d1d`, the registration commit of a plan at 0/17. Low impact today: only tests call `resolve_sha`. | A |
| 6 | The milestone lookup did not know the `[M5/8]` subject and fell back to HEAD, so M5 shows `47eae8a` instead of `69f29fe`. (Corrected during Milestone 1: M8 showing `974893c` is intended, it had no code changes.) | tooling bug | `.frontier/plans/obs_hud_capture_followups_backlog/state.json` | A |
| 7 | `commit-hint` labels plan-only changes `feat(TODO)` because the ledger `.json` is not `.md`. | tooling bug | `8ef2d1d`, `9ae2708` | A |
| 8 | Archiving a proposal looks like a deletion: `digest --backfill` moves it to `.TODO/archive/`, which `.TODO/.gitignore` ignores. | tooling bug | `plan_learn_fold.py:56`; 15 ignored proposals in the archive | C |
| 9 | Folding keeps at most 5 lines, and only from headings starting with Decisions/Proposed/Proposals. Several folded entries are a bare title. | tooling bug | `_global.json`, for example `retro_5sess_pr11_1203` | C |
| 10 | Commit bodies repeat what git stores. 19 of the last 60 commits have file-list bullets. `advance` bullets copy the plan's checkbox text, including an approval Q&A in `974893c`. | tooling bug | `git log -60` scan | A |
| 11 | The ledger repeats the plan (section 4). | design | rebuild test below | D |
| 12 | `P="sh ..."; $P` fails in zsh. | agent mistake | d3ed8b3a step 66 | E |

Tooling false positives: DEFECT-001 (`ledger_lock` compares wall clock with a file mtime, which is correct). The two
fcd0ca28 corrections are a question and a scope instruction, not corrections of a mistake.

`UNVERIFIED`: why the hook denied d3ed8b3a step 101 (the audit stores a truncated command); the causes of
0b85c491 step 59, 8b46b6e6 step 87 and d3ed8b3a step 11.

## 4. Is the ledger worth it?

One milestone's facts are stored in up to five places: the plan `.md`, `.frontier/` (local), `.TODO/ledger/<slug>.json`,
the commit body, and for proposals also `_global.json`.

Test: I copied two plan files to an empty folder, ran `init`, and compared the result with the tracked ledger.

| Ledger | Result |
| :-- | :-- |
| `obs_hud_capture_hardening_backlog.json` (not started) | **Byte-identical**: adds nothing to the `.md` |
| `obs_hud_capture_followups_backlog.json` (8/8) | Only `retrospectives` and `learn` differ, and all 7 `learn` items are already inside `retrospectives` |
| `_global.json` | Written but never read back. Its SPIKE verdicts are the only tracked copy; its proposal text is a lossy copy |

So the only unique data is the retrospectives, the SPIKE verdicts, and a parent-plan link when there is one. The CI gate
checks that the copies agree, which keeps the duplication in place instead of questioning it.

Options:

1. **Plan is the source, ledger holds only retros (recommended).** Milestones, titles and status come from the `.md`
   checkboxes. `<slug>.json` is written only once a retro exists, and holds only retros and the parent link.
   `_global.json` keeps only SPIKEs. A fresh clone rebuilds state from the `.md` plus retros.
2. **One file per plan.** Retros are written into the plan's `## Outcome` section and `.TODO/ledger/` goes away. Simplest
   to look at, but the tools must parse prose back into data, and a hand edit can break it.
3. **Keep as is.** No work; every plan commit keeps carrying the copy.

## 5. Proposed changes

**A. `commit-hint` and `advance`**
- Plan choice: skip deleted files and `learning_proposal*`; if one plan remains, use it; if several, use the active plan when
  it is among them; otherwise print no plan.
- `Plan-Milestone` comes only from `advance`, where the milestone is really finished.
- Plan-only changes become `docs(<plan>)`.
- The milestone lookup recognises the `[M<i>/<n>]` subject, so later commits are no longer credited.
- Message shape: subject, an optional "why" body, then `Verification:` and (from `advance`) `Plan-Milestone:`. No file list,
  no copied checkbox text, no `Plan:` or `Milestone Status:` lines, since the subject and trailer already say both.
- Subject-only copy: print the subject on its own first, and let `resolve_sha` fall back to the `[M7/8]` subject so nothing
  breaks when only the subject is used.

**B. "What went wrong"**
- Add `--went-wrong`; move `--notes`, `--summary`, `--decisions` and `--evidence` to a neutral `notes` field; keep the
  hypothesis text.
- `retrospective` warns when `retries >= 1` or the grade is B or lower and `--went-wrong` is missing.
- Print it in the scaffold next to "What Went Well", and require both sections in the recipe's deliverable.
- A milestone refuted by a later live check gets a `refuted_by` note, so `completed` does not hide it.

**C. Proposals stay visible**
- Add `!archive/` and `!archive/*.md` to `.TODO/.gitignore`, so archiving shows as a rename.
- Drop the folded text from `_global.json`; the archived file is the record.

**D. Ledger**: option 1 above, including the CI gate, the export contract and ARCHITECTURE.md.

**E. Retro checks (would have caught these)**

| Your question | Caught by today's retro? | Why |
| :-- | :-- | :-- |
| "What went bad" missing | No | The recipe has a root-cause matrix but never asks for this section |
| Wrong plan in the commit | No | The audit only checks that a hint was echoed, and it was |
| Plans removed | No | `git status` shows uncommitted changes only; this was already committed |
| File list repeated in commits | No | Nothing reads the commit messages |
| Ledger duplicates the plan | No | The CI gate checks that the copies match, not whether they are needed |

- New read-only check over the commits made during the audited sessions: `Plan:` points to a missing file; a `.TODO` file was
  deleted with no tracked destination; body bullets only repeat the file list; `Plan-Milestone` names an unfinished milestone;
  a ledger adds nothing to its plan.
- New recipe question: "What did we write down twice, and who reads each copy?" A script can find exact duplicates, but whether
  a record is worth keeping is a judgment, so the retro has to ask it.
- `zsh-var-command` is at its second occurrence: extend the existing Bash hook to deny `VAR="sh ..."; $VAR`.
- Record the missing correctives and the 2026-12-14 plan layout retro.

## 6. Order of work

If approved, this becomes one registered plan: A, B, C, D, E, one commit each. It should run before
`plan_layout_and_marking_plan`, whose milestones 4 and 6 edit `commit_hint.py` and the retro recipe too.

## 7. Decisions (2026-12-15)

1. **Ledger:** option 1, adjusted to its purpose: share decisions, findings and results with other machines. Plan status comes
   from the `.md`; the ledger keeps only what the `.md` cannot hold.
2. **Commit text:** short subject first, optional why, `Verification:`, milestone tag from `advance` only.
3. **Proposals:** track `.TODO/archive/`.
4. **Retro checks:** all four, plus the user's point that the retro must be adaptive. Agents log what went wrong and a better
   approach by themselves, and repeated behavior, bad or good, gets promoted into tooling or rules.

**"Why not commit everything?"** No: share results, not raw state. `.frontier/` is 215 MB, 214 MB of it scratch. A pattern scan
found home paths in 2,792 scratch files, email-like strings in 112 and secret-like strings in 57 (pattern matches, not
reviewed one by one). Logs also hold home paths. Plan states, retros, SPIKE files and retro history had no matches.

The same check found two gaps in what is shared today:
- `retro_history.jsonl` and `retro_issues.json` are local only, so another machine cannot see that a problem is recurring.
- SPIKE verdicts are exported to `_global.json` but never restored on a fresh clone.

Plan: `.TODO/shared_results_and_adaptive_retro_plan.md`
