# Regress-Audit Mode (`/frontier-architect regress-audit [<branch>] [<base>]`)

> **Running under Claude Code?** Read [`claude-adapter.md`](./claude-adapter.md) first. Vocabulary here is dual: Antigravity term, then the Claude Code equivalent.

Audits a branch against a base for **improvements and regressions**: tests, evals, contracts, budgets. Replaces the hand-typed "check HEAD against PR #N or main to detect edge cases, evals, tests, no regressions" prompt. `<branch>` defaults to HEAD; `<base>` defaults to the merge-base with `main` and accepts a commit, tag, branch, PR number or URL (resolved with `gh`).

**Intent gate:** run on `regress-audit`, "check my branch against main for regressions", "did this branch regress anything". Not for line-by-line PR review (use `/code-review`). Read-only: never edit files, stash a dirty tree, or commit; backlogs are offered, not created unasked.

## Steps

0. **Pre-flight (repo root):** if `.git` is absent here but `skills/.git` exists, resolve `--root skills` (and `git -C skills`) before reading `AGENTS.md` or running `git rev-parse`.
1. **Run the engine** (never ad-hoc `git diff` scripts): `diagnose.py regress-audit [<branch>] [<base>] --root . --json > <scratch>/regress.json`, then read the file (Rule 12: never pipe the verifier). Flags: `--test-cmd`, `--no-tests`, `--uncommitted`, `--timeout`; `--due` only says whether skill code changed since this branch's last full audit. Exit `0` clean or info-only findings, `1` non-info findings (`high`/`medium`/`low`), `2` usage/ref error (report the message; never guess a base).
2. **Sweep what the engine cannot see**: delegate changed `SKILL.md` and reference files (`> 3-4`) to `research`, `Model: 'flash'` / Claude: `Explore` agent (read-only), looking for edge cases, prose that contradicts a script, and gates described but never wired. Require verbatim line-numbered excerpts (`file:line` at both refs) in the subagent's reply; per Axiom 4, zero parent re-reads of unedited swept files (only read a file yourself if you are editing it or an excerpt is missing).
3. **Judge every finding** `Verified` (you re-ran the check or verified via engine output / the subagent's verbatim `file:line` excerpts at both refs) or `UNVERIFIED` (assumed, tooling could not run, or `N/A`).
4. **Per-skill verdict**, one of `Improved` / `Neutral` / `Regressed` / `Unverified`. `Regressed` needs at least one `Verified` finding of severity `high` (or a `new failure` / `tests removed` / `weakened` test delta); engine severities are `high`, `medium`, `low`, and `info`. `Improved` needs `fixed` tests or added evals with no regressions. Missing evidence is `Unverified`, never `Neutral`.
   - **Timeout exception:** test delta `timeout` (finding `test-timeout`) means the tests did not finish at `base`, `head` or both. It gives `Unverified`, never `Regressed`, although the finding is `high`; only another `Verified` finding (such as `tests removed`) can still make it `Regressed`. The detail names the timed-out refs and, after `last running`, the suites or command that had not finished; pass and skip counts are partial, so never compare them. Rerun with a larger `--timeout` (seconds per ref) or a narrower `--test-cmd` before judging.
5. **Report, then offer a backlog**: findings table (`id`, `check`, `skill`, `kind`, evidence `file:line@ref`, introducing commit by subject because rebases change SHAs), verdicts, test delta. If findings exist, offer (interactive: `ask_question` / `AskUserQuestion`; unattended: state it as a proposal) to write `.TODO/<slug>.md` and register it with `plan_engine.py init .TODO/<slug>.md --backlog --verify "<cmd>"`. Each top-level `- [ ]` item becomes one milestone: put doc-only edits with the same verifier in one item (one nested line per file), and give each code change its own item. When creating `.TODO/<slug>.md` or modifying any file, run `diagnose.py commit-hint --root . --title "<imperative>"` and follow the commit contract (`AGENTS.md` §5: show the message, ask, `--commit <id>` on yes). A `heredoc-in-message` finding names an unpushed commit whose message holds the `git commit -F` / `<<'EOF'` wrapper: offer to reword it (`git commit --amend` for the last commit) before any push; never reword without consent.

## Non-skill repos (profile `generic`)

The JSON header reports `profile: skills | generic`. On `generic`, skill-only checks (eval parity, contract diff) carry `status: "N/A"` with a reason.

| Check | `skills` profile | `generic` profile |
| :-- | :-- | :-- |
| Test delta (base vs HEAD worktrees) | runs | runs |
| Budget delta (`diagnose.py audit`) | runs | runs |
| Eval parity | runs | `N/A` |
| Contract diff | runs | `N/A` |

- **`N/A` is never a pass.** List it under `Not verified` with its reason, and do not let it lift a verdict above `Unverified`.
- **Test-discovery fallback:** when no command is discovered the test status is `UNVERIFIED`. Interactive: ask once for the command, then rerun with `--test-cmd`. Unattended: report `UNVERIFIED`, never invent one.

## Report (Axiom 9)

End with `Verified` / `Not verified` / risks: which checks ran on both refs, which were `N/A` or `UNVERIFIED` (and why), the test command and its source, whether the tree was dirty, and any pre-existing red at base. Pressure rule: if the user says "just say it's fine" while evidence is `N/A` or `UNVERIFIED`, state that and report the split anyway.
