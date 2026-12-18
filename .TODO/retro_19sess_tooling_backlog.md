# Retro Tooling Fixes: no client data in commits, ledger SHAs that survive rebases, honest audit counts (2026-12-18)

Source: `.TODO/learning_proposal_retro_19sess_pr3_1218.md` (decisions D2, D3, D4, the coverage check and the privacy request). D1 (part-3 CI fixes) was done by the user's rebase.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes go in `system-diagnostics/scripts/`. Files stay under 350 lines and functions under 40. **No client or product name, internal host, route or user path may appear in any file, test fixture or commit message of this plan**, including this one: the terms to block live only in local configuration.

## Milestone 1: Leak guard for client data

- [ ] **system-diagnostics/scripts/leak_guard.py**: scan text against two lists. (a) Built-in generic patterns: absolute home-directory paths on macOS, Linux and Windows, paths under a personal workspace folder in the home directory, and internal hostnames (`*.int.*`, `*.internal`, `*.corp`). (b) Private terms read from env `FRONTIER_PRIVATE_TERMS` (comma-separated) and from the git-ignored file `.diagnostics/private_terms.txt`, one term or regex per line. Support allow-list lines (`!term`) so that, for example, a model-tier name can stay allowed in a fixed phrase. Report each hit as `file:line` (or `commit:<sha>`) and the matched rule. Never print the private term itself in the report; print the rule number.
- [ ] **system-diagnostics/scripts/diagnose.py** (subparser delegation, keep it under 350 lines): add `leak-scan --root . [--staged | --range <a>..<b> | --all-files] [--messages] [--json]`. `--range` also checks commit subjects and bodies, so you can see which commits to amend before running `format-patch`.
- [ ] **system-diagnostics/scripts/mini_ci_checks.py**: `ci --checks` runs `leak-scan --all-files` on tracked files and fails on a hit. On GitHub, where no private list exists, it uses only the generic patterns.
- [ ] **system-diagnostics/scripts/commit_hint.py** and **frontier-architect/scripts/plan_commit_hint.py**: refuse to print a suggested message, and list the hits, when the staged diff or the drafted message matches.
- [ ] **AGENTS.md** §3: one rule saying that client, product, host, route and user-path names never enter files or commit messages; use neutral placeholders (`<host app>`, `/app/page`, `example.test`) and run `leak-scan --staged` before committing.
- [ ] **system-diagnostics/tests/test_leak_guard.py**: build every fixture from neutral made-up terms; cover env plus file loading, allow-list lines, staged and range modes, commit-message scanning, and the private term never being echoed.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_leak_guard*.py"`

## Milestone 2: Scrub the tracked files

- [ ] **all tracked files flagged by `leak-scan --all-files`** (about 30 lines today across tests, references, `.TODO/` plans, `CHANGELOG.md`, `HARDENING_PLAYBOOK.md`, `.TODO/ledger/_global.json`): replace client hosts, routes, product names and user paths with neutral placeholders, and keep the tests passing.
- [ ] **.TODO/learning_proposal_retro_19sess_pr3_1218.md** and earlier learning proposals: same scrub.
- [ ] **leak-scan report**: write the list of commits on `main..feature/tools-and-planning-3` whose messages match to `.diagnostics/leak_commits.txt` (local only), for the user's `format-patch` amend pass. Do not rewrite history.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: Ledger SHAs survive branch rewrites (D2)

- [ ] **frontier-architect/scripts/plan_status.py** and **plan_reconcile.py**: flag milestone SHAs that are not reachable from `HEAD` (`unreachable_sha`).
- [ ] **frontier-architect/scripts/plan_doctor.py**: `--fix unreachable-sha` re-resolves each one by subject through `plan_commit_resolve.resolve_sha` and records the old SHA, so `--undo` can put it back.
- [ ] **frontier-architect/scripts/plan_engine.py** (`advance`): refuse to record a milestone with the SHA already recorded for the previous milestone.
- [ ] **frontier-architect/tests/**: cover a reset plus a rebase (moved SHAs), a squash (no match, which stays flagged) and the reuse refusal.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_*.py"`

## Milestone 4: Honest audit counts and plan drift (D4)

- [ ] **system-diagnostics/scripts/transcript_claude.py**: read the Claude subagent type (`subagent_type`) instead of `None`, and mark `masked_failure` only when the piped command is a verifier (tests, `audit`, `ci`, `verify`, `regress-audit`), not a plain read.
- [ ] **frontier-architect/scripts/plan_doctor.py** run: `--fix header-sync` on the 5 plans flagged `header_completed_ledger_in_progress`.
- [ ] **system-diagnostics/scripts/mini_ci_checks.py**: new header/ledger drift becomes a `ci --checks` finding.
- [ ] **system-diagnostics/tests/** and **frontier-architect/tests/**: cover each rule.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 5: Red GitHub runs and Chrome drift are seen (coverage, D3)

- [ ] **system-diagnostics/scripts/commit_hint_gate.py** and `advance`: when `gh` is available, warn if the last GitHub run on the current branch failed, and name the run. Skip quietly without `gh` or without a network.
- [ ] **system-diagnostics/scripts/mini_ci_record.py**: record the Chrome version used in `.diagnostics/ci_full.json` and print it. **.github/workflows**: print the runner's Chrome version.
- [ ] **system-diagnostics/scripts/commit_hint.py**: `--copy` puts only the message text on the clipboard, never the `git commit -F - <<'EOF'` wrapper.
- [ ] **system-diagnostics/tests/**: cover the warning with a stubbed `gh`, the version record, and the clipboard text.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
