# Learning Proposal: Cross-Machine Retrospective & Claude Integrity Check (`AUTO-DAVTOH`, 2026-12-02)

## Environment Header (Verified)

| Field | Value |
|---|---|
| **Machine** | `AUTO-DAVTOH` |
| **OS & Version** | `Microsoft Windows NT 10.0.26300.0` (`Microsoft Windows [Versión 10.0.26300.9974]`) |
| **Shell** | Windows PowerShell `5.1.26100.9818` (`sh` not on PATH; Git Bash `C:\Program Files\Git\bin\sh.exe` exists) |
| **Python via `py.cmd`** | `3.15.2 (tags/v3.15.2:5e58eaa, Oct 25 2026, 17:27:03) [MSC v.1951 64 bit (AMD64)]` (`C:\Python315\python.exe`) |
| **Python via `py.sh`** | `sh` not on PowerShell PATH; via `C:\Program Files\Git\bin\sh.exe`: `3.15.2` (works) |
| **Model Tier(s) in Use** | Antigravity / Gemini 4 Neon (Medium) (this session); audited local sessions used Gemini 4 Neon (Medium/High) + Flash (`gemini-4-hydrogen-tiered-high`) research subagents. Claude Code CLI not installed (`claude: NOT FOUND`, `~/.claude` absent). |
| **Node & Chrome (CDP)** | `node` `v24.22.1` (`C:\Program Files\nodejs\node.exe`); Chrome (`C:\Program Files (x86)\Google\Chrome\Application\chrome.exe`) |
| **Git Branch & HEAD** | `feature/skill-normalizations-strengthening-2` @ `875ee36` (synced with `origin`; `git config core.autocrlf = true`) |
| **Local Tooling** | `.venv`: absent · `ruff`: NOT FOUND · `mypy`: NOT FOUND · `pytest`: NOT FOUND · MCPs: `gemini-api-docs` (`gemini_search_docs`, `gemini_get_doc`) |

Scope: Integrity & cross-OS audit of Claude's commits (`bcffe77..875ee36`, especially `54ab281`, `31d7c01`, `510d5bd`, `875ee36`) on Windows + Gemini, plus retrospective comparison against the macOS baseline [`.TODO/learning_proposal_retro_9s_1130_1202.md`](./learning_proposal_retro_9s_1130_1202.md).
Source: `diagnose.py ci --fast`, direct `unittest` runs, `diagnose.py audit`, `plan_engine.py plan-status` / `plan-doctor` (dry run), and `diagnose.py transcript-audit --vendor claude|gemini` (no raw `.jsonl` read). Every finding below is **Verified** unless marked **UNVERIFIED**.

---

## Environment Delta vs. macOS Baseline

| Dimension | macOS Baseline (`learning_proposal_retro_9s_1130_1202.md`) | Windows (`AUTO-DAVTOH`, 2026-12-02) | Status / Impact |
|---|---|---|---|
| **OS / Line Endings** | macOS (LF) | Windows 11 (`core.autocrlf=true`, CRLF checkout) | **Verified** — Breaks `test_retrospective_recipes.py:69` (`SKILL.md` 12,048 B CRLF vs 11,963 B LF `< 12000`) |
| **POSIX File Permissions** | macOS (`st_mode & 0o100` works on extensionless files) | Windows NTFS (`chmod(0o755)` does not set `0o100` on extensionless files) | **Verified** — Breaks `test_expose_and_pr_flags.py:83` (`AssertionError: 0 is not true`) |
| **Launcher (`py.sh` vs `py.cmd`)** | `py.sh` runs natively; `py.cmd` tests skipped (5 skipped in `frontier-architect`) | `py.cmd` runs natively; `PyShLauncherTests` skipped (2 skipped: `sh not available on this Windows host`) | **Verified** — `py.sh` works under Git Bash `sh.exe`, not default PowerShell |
| **Mini-CI `--fast` (`5` suites)** | Reported `system-diagnostics` 580 OK, `frontier-architect` 204 OK (5 skipped); `refactor-monolith` / `app-debugger` not run | `validate_skills` PASS (10 skills) · `app-debugger` 47 OK · `frontier-architect` **FAIL** (204: 1 fail, 2 skip; stops Mini-CI) · `refactor-monolith` 182 OK (direct) · `system-diagnostics` **FAIL** (586: 1 fail, 0 skip; direct) | **Verified** — Both failures are **100% OS-specific** (Windows CRLF + Windows NTFS `st_mode`), zero Gemini/logic regressions |
| **Transcript Vendor & Sessions** | 9 Claude Code sessions (`--vendor claude`), single tier (`models=1`), 0 subagents | 0 Claude sessions (`~/.claude` absent); 10 newest Gemini sessions (`--vendor gemini`): 5 parent Neon (Medium/High) + 5 Flash research subagents | **Verified** |
| **Masked Failures** | 9 masked failures across 9 Claude sessions (8 from `| head/tail`) | `None` (not emitted for Antigravity/Gemini transcripts) | **Verified** |
| **Commit-Hint Rate** | 3/9 (33%) assistant-echoed before `510d5bd` fix | 4/5 (80%) on Gemini parent sessions (`350bc2a1`, `e8a8704a`, `92933a58`, `95bfc188`); 0/5 on research subagents (expected) | **Verified** |
| **`LEARN_QUEUE.md` vs `plan-status`** | Clean after `510d5bd` (`none` in all 4 candidate sections) | Stale local `.frontier/` (gitignored): shows `retro_v3` `0/4` (vs `plan-status` `13/18`), lists `latent_defect_protocol_execution_report` as `in_progress`, and holds 10 unresolved `/learn` candidates (5 Project, 5 Skill) | **Verified** |
| **Plan Portfolio Drift** | 6 drifted plans fixed on macOS via `plan-doctor --fix all` (gitignored `.frontier/` ledger) | 30 plans, **3 with drift** (`plan-status`): `plan-doctor` dry run proposes 2 fixes (`header-sync` on `frontier_architect_continue_implementation_plan`, `classify` on `latent_defect_protocol_execution_report`) | **Verified** |
| **Tooling (`.venv`, `ruff`/`mypy`, Node, Chrome)** | macOS tooling (**UNVERIFIED** exact versions) | No `.venv`, no `ruff`/`mypy`/`pytest`; Node `v24.22.1` + Chrome present (CDP tests ran and passed) | **Verified** (Windows) / **UNVERIFIED** (macOS) |

---

## Part 1. Chronology & Integrity of Claude Changes (`bcffe77..875ee36`)

### 1A. Claude Commit Integrity Check (Windows + Gemini)

| Commit | Summary | Windows Compatibility | Gemini Compatibility | `diagnose.py audit` |
|---|---|---|---|---|
| `f7c4b82`, `f1b7024` | Budget splits & transcript auditor hardening | **Verified PASS** (all tests pass) | **Verified PASS** | `test_static_auditor.py` (19 methods) & `test_transcript_auditor.py` (547L, 13/23 methods) flagged `DEFECTS_FOUND` (pre-existing test-file budget debt) |
| `66908b8` | P4 SSOT tooling state-drift fixes | **Verified PASS** | **Verified PASS** | PASS |
| `3a4c57a`, `cb2a8ec`, `2f2caa9` | `plan-status` & `plan-doctor` | **Verified PASS** (all tests pass; CLI verified live) | **Verified PASS** | PASS (`plan_engine.py` at 349L, 1L below soft ceiling) |
| `54ab281` | P2 `expose_cli.py` + `pr_description.py` | **Verified FAIL (OS-specific)**: `test_expose_and_pr_flags.py:83` asserts POSIX `st_mode & 0o100` on Windows; also pushed `frontier-architect/SKILL.md` to 11,963 B LF (12,048 B CRLF → fails `test_retrospective_recipes.py:69`) | **Verified PASS** (`expose --install` generates `.cmd` shims on Windows; `test_windows_shims_use_cmd_extension` passes) | PASS |
| `31d7c01` | P3 native `arch_graph.py` | **Verified PASS** (`test_arch_graph.py` passes) | **Verified PASS** | PASS |
| `510d5bd` | Retro 9s Decisions 1–5 (`--cids` split, `commit_hint_echoed`, queue filter, `AGENTS.md` rule 12) | **Verified PASS** (all new unit tests pass; `AGENTS.md` rule 12 mentions POSIX `set -o pipefail` without noting PowerShell file-redirect equivalent, minor) | **Verified PASS** | `transcript_auditor.py` at 348L (2L below soft ceiling) |
| `875ee36` | `diagnose.py commit-hint` for retrospectives | **Verified PASS** (`test_commit_hint.py` passes on Windows) | **Verified PASS** (`retrospective-gemini.md` updated in parity with `retrospective-claude.md`) | PASS |

- **Skill-creator / evals integrity (`validate_skills.py`)**: **Verified PASS** — all 10 skills discovered (`app-debugger`, `claude-md-improver`, `flutter-bluestacks`, `frontier-architect`, `git-history-purger`, `refactor`, `refactor-monolith`, `skill-creator`, `skill-manager`, `system-diagnostics`); syntax, eval manifests (`evals/evals.json`, `trigger_eval.json`), and CLI smoke checks all passed.

### 1B. Local Transcript Audit (`--vendor claude` vs `--vendor gemini`)

- `diagnose.py transcript-audit --list --vendor claude`: **0 sessions** on `AUTO-DAVTOH` (**Verified** — `~/.claude` does not exist).
- `diagnose.py transcript-audit --vendor gemini --cids 85b59e25,350bc2a1,ccaa5119,e8a8704a,3f9bee08,92933a58,abcd9969,335f411f,017e7703,95bfc188` (newest 10 sessions, excluding this live session `8fa44423`):

| # | CID | Start (UTC) | Role | Model Tier | Steps | Fails | Subagents | Dup Reads | Grade Cap | Commit Hint | Learning Block |
|---|---|---|---|---|---:|---:|---:|---:|:--:|:--:|:--:|
| 1 | `95bfc188` | 12-02 13:35 | Parent (`step_4_alerts_ru`) | Gemini 4 Neon (Medium) | 155 | 1 | 1 (`017e7703`) | 2 | C | **yes** | **yes** |
| 2 | `017e7703` | 12-02 13:36 | Research subagent | Flash (`hydrogen-tiered-high`) | 68 | 2 | 0 | 0 | B | no | no |
| 3 | `335f411f` | 12-02 15:23 | Parent (`session3_regress`) | Gemini 4 Neon (High) | 88 | 0 | 1 (`abcd9969`) | 3 | B | no | no |
| 4 | `abcd9969` | 12-02 15:24 | Research subagent | Flash (`hydrogen-tiered-high`) | 140 | 1 | 0 | 0 | B | no | no |
| 5 | `92933a58` | 12-02 16:08 | Parent (`step_5_dvr_times`) | Gemini 4 Neon (Medium) | 147 | 4 | 1 (`3f9bee08`) | 0 | C | **yes** | **yes** |
| 6 | `3f9bee08` | 12-02 16:09 | Research subagent | Flash (`hydrogen-tiered-high`) | 46 | 1 | 0 | 0 | A | no | no |
| 7 | `e8a8704a` | 12-02 16:33 | Parent (`step_5_dvr_times`) | Gemini 4 Neon (Medium) | 131 | 0 | 1 (`ccaa5119`) | 6 | B | **yes** | **yes** |
| 8 | `ccaa5119` | 12-02 16:34 | Research subagent | Flash (`hydrogen-tiered-high`) | 45 | 3 | 0 | 0 | B | no | no |
| 9 | `350bc2a1` | 12-02 16:54 | Parent (`step_5_dvr_times`) | Gemini 4 Neon (Medium) | 118 | 3 | 1 (`85b59e25`) | 2 | C | **yes** | **yes** |
| 10 | `85b59e25` | 12-02 16:55 | Research subagent | Flash (`hydrogen-tiered-high`) | 74 | 3 | 0 | 0 | B | no | no |

*(All 10 sessions were executed on an external application repo, not `skills/`; **Verified** from audit prompts/filenames.)*

---

## Part 2. Root-Cause Matrix

| # | Finding | Class | Evidence | Proposed Fix |
|---|---|---|---|---|
| 1 | `frontier-architect/tests/test_retrospective_recipes.py:69` fails on Windows (`AssertionError: 12048 not less than 12000`), stopping `diagnose.py ci --fast` at step 3/5 | **tooling bug** (OS-specific CRLF) | `test_retrospective_recipes.py:68-69`: line 68 checks LF-normalized bytes (`11963 < 12000`, PASS), line 69 redundantly checks raw `read_bytes()` (`12048 >= 12000`, FAIL on `core.autocrlf=true`) | Remove redundant raw-byte assertion on line 69 (keeping LF-normalized check on line 68) **and/or** trim ~60 bytes from `frontier-architect/SKILL.md` for headroom. |
| 2 | `system-diagnostics/tests/test_expose_and_pr_flags.py:83` fails on Windows (`AssertionError: 0 is not true` on `shim.stat().st_mode & 0o100`) | **tooling bug** (OS-specific POSIX mode bit) | `test_expose_and_pr_flags.py:79-85` forces `windows=False` and asserts `0o100` on an extensionless file; Windows NTFS never sets `0o100` on extensionless files | Guard `self.assertTrue(shim.stat().st_mode & 0o100)` with `if os.name != "nt":` (or `sys.platform != "win32"`). |
| 3 | `test_transcript_auditor.py` (547L, 13 & 23 methods) and `test_static_auditor.py` (19 methods) fail `diagnose.py audit`; `plan_engine.py` (349L) and `transcript_auditor.py` (348L) are 1–2L from soft ceiling | **tooling debt** | `diagnose.py audit --path <changed files>` | Split `test_transcript_auditor.py` & `test_static_auditor.py` before adding more tests; watch `plan_engine.py` / `transcript_auditor.py` on next edit. |
| 4 | Local `.frontier/LEARN_QUEUE.md` & `.frontier/` ledger drift on Windows (`retro_v3` `0/4` vs `13/18`, `frontier_architect_continue_implementation_plan` `in_progress` vs `completed`, `latent_defect_protocol_execution_report` listed as plan) | **tooling friction** (gitignored `.frontier/` per machine) | `plan-status`, `plan-doctor` dry run (2 fixes), `.frontier/LEARN_QUEUE.md` | Run `plan_engine.py plan-doctor --root . --fix all` and `plan_engine.py digest --queue --write-queue` on Windows after pulling cross-machine commits. |
| 5 | Gemini research subagents (`85b59e25`, `ccaa5119`, `017e7703`) show recurring `read_fail` path-guess errors (2–3 per subagent) | **agent mistake** | `transcript-audit` flags on `85b59e25` (steps 6,7,23), `ccaa5119` (steps 4,5,6), `017e7703` (steps 7,15) | Remind `research` subagents to run `git ls-files` / `find_by_name` before `read_file` (already in rules; no new prose needed). |
| 6 | Gemini parent sessions (`95bfc188`, `92933a58`, `e8a8704a`) exceed 120 steps (131–155 steps), and `350bc2a1` step 111 passed an unrecognized flag `--learn-project` to `plan_engine.py` | **agent mistake** | `transcript-audit` on `95bfc188` (155), `92933a58` (147), `e8a8704a` (131), `350bc2a1` step 111 | Keep milestones tighter (`~40–90` steps) and check `cli-cheatsheet.md` for `plan_engine.py retrospective` flags (`--learn` vs `--learn-project`). |

---

## Part 3. Learning Scaffold & `/learn` Audit

- **`.frontier/LEARN_QUEUE.md` (Windows local, Verified)**:
  - Lists 29 plans (stale; `plan-status` shows 30 plans + 1 artifact).
  - Contains **10 unresolved `/learn` candidates** (5 Project, 5 Skill & Tooling) — notably:
    - *Skill*: `"Run plan_engine.py verify from the plan git root (skills/) when the workspace root is a parent directory"` (relevant to this exact workspace layout `config/` → `skills/`).
    - *Project*: `"Preserve first-seen path casing when normalizing Windows paths for parallel edit counters; derive Claude bg_launch from tool_use run_in_background..."` (likely already implemented — **UNVERIFIED** until checked against `transcript_claude.py`, candidate for cleanup).
  - `Tooling & Script Gaps`: `none`; `Escalated Root Causes`: `none`.
- **`LEARNING_SCAFFOLD.md`**: per-plan files under `.frontier/plans/<slug>/` were not opened (**UNVERIFIED**).
- **Rules & `AGENTS.md` size check (Verified)**:
  - `skills/CLAUDE.md`: **12 bytes** (`@AGENTS.md`).
  - `skills/AGENTS.md`: **8,615 bytes** (well under the 24,000-byte threshold; safe for small additions if needed, though findings #1 and #2 are SSOT code/test fixes, not prose rules).

---

## Part 4. Plan Portfolio & Granularity Alignment

### Plans Present on `AUTO-DAVTOH` (`.TODO/*.md`) Absent from macOS Proposal (`learning_proposal_retro_9s_1130_1202.md`)

Total `.TODO/*.md` files on `AUTO-DAVTOH`: **37** (**Verified**).
Mentioned in `learning_proposal_retro_9s_1130_1202.md`: **8** (`cdp_load_race_and_ci_flake_parity_plan`, `debug_hud_ux_refinements_backlog`, `diagnostics_and_debugging_architecture_plan`, `diagnostics_and_debugging_architecture_plan_refined`, `diagnostics_trace_and_brief_hardening_plan`, `learning_proposal`, `plan_status_and_doctor_plan`, `retro_v3_tooling_cli_graph_and_history_plan`).

**Absent from the macOS proposal (29 files: 22 plans + 1 report artifact + 6 prior `learning_proposal*` files):**
- **Completed plans (17)**: `debug_hud_picker_filter_sort_and_drag_plan`, `debug_hud_trace_chips_export_and_dirty_state_plan`, `diagnostics_budget_and_auditor_hygiene_plan`, `frontier_architect_continue_implementation_plan` *(drifted: header completed, ledger in_progress)*, `mini_ci_agnosticism_and_parity_plan`, `mini_ci_engine_plan`, `observation_confirmation_provenance_and_plan_gate_plan`, `observation_hud_ux_v1_1_plan`, `reconvert_ui_and_skill_hardening_plan`, `retrospective_claude_support_plan`, `step_1_observation_store_cli`, `step_2_devtools_observation_hud`, `step_3_wire_routes_and_contract`, `step_4_remote_pull_and_conformance`, `step_6a_observation_docs_and_debugger`, `step_6b_audit_mode_and_repo_docs`, `universal_debug_observation_connector_plan`.
- **Unknown-status plans (5)**: `latent_defect_and_smell_protocol_plan`, `opportunistic_formatter_and_line_discipline`, `refactor_monolith_architecture_elevation_plan`, `step_3_session_discovery_ledger`, `unified_changelog_and_archiving_plan`.
- **Artifact (1)**: `latent_defect_protocol_execution_report` *(flagged by `plan-doctor` dry run for `classify`)*.
- **Learning proposals (6)**: `learning_proposal_retro_4591_a2c4`, `learning_proposal_retro_9s_1130_1202`, `learning_proposal_retro_m1_3_obs_m1`, `learning_proposal_retro_m5`, `learning_proposal_retro_remaining_6`, `learning_proposal_retro_status_commit_hint`.

*(Note: all 37 files are tracked in git on this branch; the macOS proposal only listed the subset active/discussed during its 9-session window.)*

### Granularity & Roadmap Alignment
- `retro_v3_tooling_cli_graph_and_history_plan`: `13/18` in `plan-status` (M2 `54ab281`, M3 `31d7c01`, P4 `66908b8` landed; remaining tasks ready to finish).
- `diagnostics_and_debugging_architecture_plan_refined` (`16/20`, 20 uncheckboxed bullets) and `diagnostics_trace_and_brief_hardening_plan` (`7/9`, 2 uncheckboxed bullets) remain `IN_PROGRESS`.

---

## Part 5. Proposed Changes (Diffs Only — Not Applied)

### Decision 1: Fix Windows CRLF test failure in `test_retrospective_recipes.py` (Recommended)
```diff
--- a/frontier-architect/tests/test_retrospective_recipes.py
+++ b/frontier-architect/tests/test_retrospective_recipes.py
@@ -66,7 +66,6 @@ class TestRouting(unittest.TestCase):
         skill = SKILL_DIR / "SKILL.md"
         self.assertIn("retrospective-recipe.md", _read(skill))
         self.assertLess(len(skill.read_bytes().replace(b"\r\n", b"\n")), SKILL_MD_LIMIT)
-        self.assertLess(len(skill.read_bytes()), SKILL_MD_LIMIT)
```
*(Optional companion: trim ~60 bytes from `frontier-architect/SKILL.md` so even raw CRLF stays `< 12000`.)*

### Decision 2: Fix Windows NTFS `st_mode` test failure in `test_expose_and_pr_flags.py` (Recommended)
```diff
--- a/system-diagnostics/tests/test_expose_and_pr_flags.py
+++ b/system-diagnostics/tests/test_expose_and_pr_flags.py
@@ -80,7 +80,8 @@ class ExposeCliTest(unittest.TestCase):
         first = expose_cli.install(self.bin, windows=False)
         self.assertEqual(first["diagnose"], "written")
         shim = self.bin / "diagnose"
-        self.assertTrue(shim.stat().st_mode & 0o100)
+        if os.name != "nt":
+            self.assertTrue(shim.stat().st_mode & 0o100)
         second = expose_cli.install(self.bin, windows=False)
         self.assertEqual(second["diagnose"], "skipped (installed)")
```
*(Also import `os` at top of `test_expose_and_pr_flags.py`.)*

### Decision 3: Run `plan-doctor --fix all` + refresh `.frontier/LEARN_QUEUE.md` locally on Windows (Recommended)
- Runs `plan_engine.py plan-doctor --root . --fix all` (applies the 2 local `.frontier/` ledger fixes) and `plan_engine.py digest --queue --write-queue` (clears stale `0/4` and artifact pollution in local gitignored `.frontier/LEARN_QUEUE.md`).

### Decision 4: Split over-budget test files (`test_transcript_auditor.py` 547L, `test_static_auditor.py` 19 methods)
- Optional follow-up slice to clear `diagnose.py audit` `DEFECTS_FOUND` warnings on test files touched by Claude.

### Decision 5: Open review
- Any additional observations, corrections to this learning proposal, or extra requests before applying fixes?
