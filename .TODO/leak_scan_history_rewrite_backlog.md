# Leak Scan Follow-ups: per-commit history, author identities and a guided scrub (2026-12-18)

Source: the history rewrite of the three stacked tools-and-planning branches (PRs 15 to 17). Three gaps showed up while doing it by hand:

1. `leak-scan --range A..B` reads the net diff of the range, so a line that one commit adds and a later commit scrubs is never reported. Scanning the same range one commit at a time found 54 hits in 18 commits; the range scan reported only the 5 commit-message hits.
2. Author and committer names and emails are never scanned. A work-email domain that is on the private list was the author of 72 of 73 commits.
3. The scrub itself (replacement map, `git filter-repo` run, checks, `format-patch` and bundle) took about 20 manual steps.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared fixes go in `system-diagnostics/scripts/`. Files under 350 lines, functions under 40. **No client or product name, internal host, route, user path or work email may appear in any file, test fixture or commit message of this plan**: build every fixture from made-up terms.

## Milestone 1: Range scans see every commit

- [x] **system-diagnostics/scripts/leak_scan.py**: `--range A..B` scans each commit's own added lines (`git show -U0 <sha>`), not the net diff, and reports `commit:<sha> file:line`. Keep `--net` for today's behavior.
- [x] **system-diagnostics/tests/test_leak_guard*.py**: a commit that adds a term and a later commit that removes it is still reported; `--net` does not report it.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_leak_*.py"`

## Milestone 2: Author and committer identities

- [x] **system-diagnostics/scripts/leak_scan.py**: `--range` (and `--messages`) also scans author and committer name and email of each commit; report `commit:<sha> author` or `committer` with the rule, never the value.
- [x] **system-diagnostics/scripts/commit_hint.py**, **frontier-architect/scripts/plan_commit_hint.py** and `advance`: refuse when the identity that would author the commit (`GIT_AUTHOR_EMAIL`, else `git config user.email`) matches a private term, and print the fix (`git config user.email <personal address>` in this repo).
- [x] **tests**: identity hit in a range, identity hit before commit, allow entry for an identity.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_leak_*.py"`

## Milestone 3: Guided scrub (`leak-scan --rewrite-kit`)

- [x] **system-diagnostics/scripts/leak_rewrite.py** (new): for `--range A..B --rewrite-kit <dir under .diagnostics/>`, write (a) every unique leaking line with its first commit, (b) a draft `replacements.txt` for `git filter-repo --replace-text` and `--replace-message`, with one commented line per hit to fill in, (c) a draft `mailmap` for identity hits, and (d) `run.sh` that clones the branches into a temp dir, runs `git filter-repo`, and writes `format-patch` series per branch and one bundle. Never rewrites the user's own repo.
- [x] **system-diagnostics/scripts/leak_rewrite.py** `--check-kit <dir>`: on the rewritten clone, check commit counts per branch, that the last branch's tree equals the old one when the scrub is already committed, a per-commit `leak-scan` with zero hits, and that the patches applied with `git am` give the same trees.
- [x] **system-diagnostics/references/** and `SKILL.md`: a short recipe; say that GitHub keeps old SHAs reachable after a force-push until support purges them.
- [x] **tests**: a temp repo with three stacked branches; skip when `git filter-repo` is absent.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_leak_*.py"`
