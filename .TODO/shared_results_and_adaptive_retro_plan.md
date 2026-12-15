# Shared Results and Adaptive Retro: one source per fact, honest commit hints, retros that learn from mistakes

Source: `.TODO/archive/learning_proposal_retro_6sess_1215.md` (findings 1 to 12, decisions in section 7).

Rules: one milestone = one commit = one `plan_engine.py advance`. Share results (decisions, findings, SPIKE verdicts, retros, recurring issues), never raw state (scratch, logs, session ids, absolute paths). Files near the 350-line limit (`plan_telemetry.py`, `plan_scaffold.py`, `plan_cli_helpers.py`, `plan_ledger_export.py`, `plan_engine.py`, `mini_ci_detect.py`) get new modules, not new logic. Run this before `plan_layout_and_marking_plan`, whose milestones 4 and 6 edit `commit_hint.py` and the retro recipe.

## Milestone 1: Commit messages that name the right plan and repeat nothing

- [x] **system-diagnostics/scripts/commit_hint.py**: choose the plan from changed `.TODO/*.md` files that still exist and are not `learning_proposal*`; one left: use it; several: the active plan from `.frontier/state.json` if it is among them, else none. Never emit `Plan-Milestone`. Plan-only changes become `docs(<plan>)`.
- [x] **system-diagnostics/scripts/commit_hint.py**: print the subject alone first, then the full heredoc: subject, optional `--why` text, `Verification:`. Drop the file list, `Plan:` and `Milestone Status:`.
- [x] **frontier-architect/scripts/plan_commit_hint.py**: same shape for `advance`, keeping `Plan-Milestone`; stop copying checkbox text into the body.
- [x] **frontier-architect/scripts/plan_commit_resolve.py**: `resolve_sha` falls back to the `[M<i>/<n>]` subject when the trailer is missing. Correction found while working: `advance` already stores `pending:`; the wrong commit came from the lookup not knowing the `[M<i>/<n>]` subject and falling back to HEAD (M5 of `obs_hud_capture_followups_backlog`). M8 is intended: a milestone with no code changes records the commit it was verified at.
- [x] **system-diagnostics/tests/test_commit_hint.py**, **frontier-architect/tests/test_plan_commit_resolve.py**: the exact `9ae2708` change list (two deleted proposals, two changed plans), a registration commit that must not claim milestone 1, and a subject-only commit that still resolves.
- [x] **AGENTS.md**, **system-diagnostics/references/run-state-and-guards.md**: update the commit convention to the new shape.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: Retros record what went wrong and promote what repeats

- [x] **frontier-architect/scripts/plan_cli_retro.py**: add `--went-wrong` and `--better` (the improved approach), both accepting an explicit `none`; move `--notes`, `--summary`, `--decisions` and `--evidence` to a neutral `notes` field; keep the `--hypotheses` text next to the count.
- [x] **frontier-architect/scripts/plan_retro_signals.py**: new module; when `--went-wrong` is missing, suggest entries from evidence (retries, audit failures, hook denials, refuted hypotheses, user corrections) and warn. Add `refuted_by` for a milestone that a later live check disproves.
- [x] **frontier-architect/scripts/retro_history.py**: `record` accepts practice tags as well as finding tags; `trend` proposes a tooling or rule fix for a problem seen twice, and proposes adopting a good practice seen twice. Proposals only; the user decides.
- [x] **frontier-architect/scripts/plan_scaffold.py**: show "What Went Wrong" with its better approach beside "What Went Well".
- [x] **frontier-architect/tests/test_retro_history.py**, **frontier-architect/tests/test_plan_retro_signals.py**: neutral notes never land in `went_well`; a retro with retries and no `--went-wrong` warns; a good practice seen twice is proposed for adoption.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"`

## Milestone 3: Archived proposals stay in git

- [x] **.TODO/.gitignore**: add `!archive/` and `!archive/*.md`; check the 15 ignored proposals for home paths, emails and secrets before they are added.
- [x] **frontier-architect/scripts/plan_ledger_export.py**: drop `folded_learn` from `_global.json`; the archived file is the record.
- [x] **frontier-architect/scripts/plan_learn_fold.py**: warn when the archive destination is ignored by git.
- [x] **frontier-architect/tests/test_plan_learn_fold.py**: temp git repo where archiving a tracked proposal shows as a rename, and the ignored case warns.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_*.py"`

## Milestone 4: Slim ledger that shares results across machines

- [x] **frontier-architect/scripts/plan_ledger_export.py**: `<slug>.json` holds only retrospectives and the parent link, and is written only when one exists; titles, status, milestones and the duplicate `learn` list go.
- [x] **frontier-architect/scripts/plan_shared_results.py**: new module; `_global.json` carries SPIKE specs and verdicts, retro history and recurring issues, with session ids (`cids`), absolute paths and timestamps stripped. Merging two machines keeps both sides' entries.
- [x] **frontier-architect/scripts/plan_shared_results.py**: restore on a fresh clone: plan state from the `.md`, retros from `<slug>.json`, SPIKEs and retro history from `_global.json`; never overwrite local data. A SPIKE verdict whose evidence is only a `.frontier/scratch` path warns, because other machines cannot open it.
- [x] **system-diagnostics/scripts/mini_ci_detect.py**, **frontier-architect/references/ledger-export-contract.md**, **ARCHITECTURE.md**: move the CI gate, contract (schema v2, v1 still readable) and docs to the slim shape.
- [x] **frontier-architect/tests/test_plan_ledger_migration.py**: a clone without `.frontier/` gets the same milestones, retros, SPIKE verdicts and issue counts as the source; no exported file contains a home path, session id or email.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 5: Retro checks that catch this class of problem

- [x] **system-diagnostics/scripts/retro_commit_check.py**: new read-only check over the commits made during the audited sessions: `Plan:` names a missing file, a `.TODO` file deleted with no tracked destination, body bullets that only repeat the file list, `Plan-Milestone` for an unfinished milestone, a ledger that adds nothing to its plan. Wire it into `transcript-audit` with a few lines.
- [x] **frontier-architect/references/retrospective-recipe.md**: require "What went well" and "What went wrong, and a better approach", and ask in every retro what was written down twice and who reads each copy.
- [x] **.claude/hooks/block_piped_verifiers.py**: also deny `VAR="sh ..."; $VAR` with a message that shows the function form.
- [x] **system-diagnostics/tests/test_retro_commit_check.py**, **system-diagnostics/tests/test_block_piped_verifiers_hook.py**: `9ae2708` and `8ef2d1d` as fixtures must be flagged; `VAR=path; sh "$VAR"` stays allowed.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
