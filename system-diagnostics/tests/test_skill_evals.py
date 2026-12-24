#!/usr/bin/env python3
"""Skill evaluation and regression test suite for system-diagnostics.

Validates that SKILL.md adheres to /skill-creator standards and satisfies
all evaluation scenario expectations without regressions.
Zero external dependencies; standard library Python 3.10+ only.
"""

import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EVALS_FILE = SKILL_DIR / "evals" / "evals.json"
SKILL_MD = SKILL_DIR / "SKILL.md"

# Ordered (trigger_terms_any, required_regexes_all, label)
_RULES: list[tuple[tuple[str, ...], tuple[str, ...], str]] = [
    # Session 5 surfaces first: generic triggers below (e.g. "diagnose.py run") would shadow them.
    (("router_bare_di_lookup",), (r"ROUTER_BARE_DI_LOOKUP", r"routers/\*\*/\*\.py"), "scan ROUTER_BARE_DI_LOOKUP"),
    (("depends(get_db)",), (r"Depends\(get_db\)",), "router DI fix Depends(get_db)"),
    (("router di guard",), (r"request\.app\.state", r"test/fake scopes"), "router DI exemptions"),
    (("hidden_attr_specificity_override",), (r"HIDDEN_ATTR_SPECIFICITY_OVERRIDE",), "surface HIDDEN_ATTR_SPECIFICITY_OVERRIDE"),
    (("#id[hidden]",), (r"#id\[hidden\] \{ display: none \}",), "hidden attr override rule"),
    (("hidden attribute override",), (r"--verify", r"HIDDEN_ATTR_SPECIFICITY_OVERRIDE"), "surface --verify hidden attr"),
    (("tracked-run ledger",), (r"runs list", r"runs status <id>", r"runs tail <id> --lines N"), "runs list/status/tail"),
    ((".diagnostics/runs/<id>/",), (r"\.diagnostics/runs/<id>/state\.json", r"timeout"), "run state.json ledger"),
    (("audit --only",), (r"audit --only smells\|ruff\|mypy", r"--stage-timeout"), "audit --only / --stage-timeout"),
    (("diagnose_quiet=1",), (r"DIAGNOSE_QUIET=1", r"no `--quiet` flag"), "DIAGNOSE_QUIET quiet runs"),
    (("zero-argument commit-hint",), (r"commit-hint", r"zero arguments"), "zero-arg commit-hint"),
    (("files line and the commit id line",), (r"files: N", r"commit: commit-hint --commit <id>", r"No heredoc"), "commit-hint agent layout"),
    (("commits only after consent",), (r"Commits only through `--commit <id>`", r"after consent"), "commit-hint --commit after consent"),
    (("heredoc-in-message guard",), (r"heredoc-in-message", r"unpushed commit"), "commit-message wrapper guard"),
    (("3-tier", "diagnose.py all"), (r"diagnose\.py\s+all|3-tier",), "Unified 3-tier / diagnose.py all"),
    (("axiom 9", "honest verification"), (r"axiom\s*9|honest verification|verified|unverified|skipped",), "Axiom 9 reporting"),
    (("auto-probe", "auto-detect"), (r"auto-probe|auto-detect|ports?|8000|3000",), "Auto-probing"),
    (("strict",), (r"--strict",), "--strict option"),
    (("diagnose.py ui", "cdp"), (r"diagnose\.py\s+ui|cdp",), "diagnose.py ui / CDP"),
    (("--live", "devtoolsactiveport"), (r"--live|devtoolsactiveport|visible",), "--live flag"),
    (("audit-layout", "bounding box", "overflow"), (r"--audit-layout|bounding box|overflow|domrect",), "--audit-layout"),
    (("headless",), (r"--headless",), "--headless"),
    (("diagnose.py container", "docker stats"), (r"diagnose\.py\s+container|docker stats|docker top",), "Container audit"),
    (("sync-check", "md5"), (r"--sync-check|md5",), "Sync check"),
    (("traceback", "--lines", "exception"), (r"--lines|traceback|exception",), "Traceback scan"),
    (("diagnose.py surface", "html element id"), (r"diagnose\.py\s+surface|html element ids?",), "Surface scanning"),
    (("--verify", "cross-verify"), (r"--verify", r"--strict"), "Surface cross-contract --verify"),
    (("window.*", "global"), (r"window\.\*|global",), "Window globals"),
    (("!important",), (r"!important",), "!important count"),
    (("diagnose.py tests", "virtualenv", ".venv"), (r"diagnose\.py\s+tests|virtualenv|\.venv",), "Virtualenv test runner"),
    (("diagnose.py audit", "code smell audit"), (r"diagnose\.py\s+audit|static quality",), "Static quality audit"),
    (("import ladder", "--smells"), (r"import ladder|--smells|try\.\.\.except\s+importerror",), "Import ladder smells"),
    (("callable smoke", "--callable-smoke"), (r"--callable-smoke|callable smoke",), "Callable smoke tests"),
    (("top 5", "token budget"), (r"top\s*5|token-budget",), "Token budgeting / top 5"),
    (("--vendor auto|gemini|claude",), (r"--vendor\s+auto\|gemini\|claude", r"--list", r"--plan"), "transcript-audit --vendor / --list / --plan"),
    (("user_rejected",), (r"user_rejected", r"excluded from failures/grade caps"), "transcript-audit user_rejected exclusion"),
    (("informational - note", "declined tool calls"), (r"user_rejected", r"- NOTE"), "transcript-audit user_rejected - NOTE"),
    (("transcript-audit",), (r"transcript-audit", r"--latest|--cids"), "transcript-audit command"),
    (("parallel same-file", "duplicate subagent"), (r"--json", r"parallel same-file|subagent duplicate"), "transcript-audit JSON metrics"),
    (("grade cap", "--brain-dir", "agy_brain_dir"), (r"grade cap", r"--brain-dir|AGY_BRAIN_DIR"), "transcript-audit grade caps & brain-dir"),
    (("--path src/", "multiple files or directories"), (r"diagnose\.py\s+scan", r"--path\s+<paths\.\.\.>|one or more files/directories"), "Multi-path scan --path"),
    (("--deep", "extended rules"), (r"--deep", r"--all"), "scan --deep / --all"),
    (("--prune",), (r"--prune", r"vanished|resolved"), "scan --prune"),
    (("diagnose.py scan",), (r"diagnose\.py\s+scan",), "Polyglot scan"),
    (("dual-key",), (r"dual-key|defect-xxx",), "Dual-key IDs"),
    (("single source of truth", "ssot"), (r"single source of truth|ssot|defect_catalog\.json",), "SSOT catalog"),
    (("scaffold-defect",), (r"scaffold-defect",), "Scaffold defect"),
    (("dual-track", "/app-debugger"), (r"dual-track|/app-debugger|frontier-architect",), "Dual-track remediation"),
    (("probe list",), (r"diagnose\.py\s+probe\s+list",), "probe list"),
    (("probe run camera_hardware",), (r"diagnose\.py\s+probe\s+run\s+camera_hardware",), "probe run camera_hardware"),
    (("probe new",), (r"diagnose\.py\s+probe\s+new",), "probe new"),
    (("probe save",), (r"diagnose\.py\s+probe\s+save",), "probe save"),
    (("changelog add",), (r"diagnose\.py\s+changelog\s+add", r"--title"), "changelog add"),
    (("150 lines", ".changelogs/"), (r"150", r"\.changelogs/"), "changelog 150-line cap & sharding"),
    (("changelog migrate",), (r"diagnose\.py\s+changelog\s+migrate",), "changelog migrate"),
    (("changelog show", "changelog status"), (r"changelog\s+show\s+--recent\s+3", r"changelog\s+status"), "changelog show/status"),
    (("resolve-defect",), (r"diagnose\.py\s+resolve-defect\s+--id", r"--note"), "resolve-defect"),
    (("dismiss-defect",), (r"diagnose\.py\s+dismiss-defect\s+--id", r"--reason"), "dismiss-defect"),
    (("--elevate",), (r"scaffold-defect\s+--id.*--elevate",), "scaffold-defect --elevate"),
    (("package-skill",), (r"diagnose\.py\s+package-skill",), "package-skill"),
    (("temp-stages", "ssot shims"), (r"temp-stage", r"ssot shims"), "temp-stage SSOT shims"),
    (("package_skill.py",), (r"package_skill\.py", r"tests/"), "package_skill.py strip tests"),
    (("--eval-file",), (r"--eval-file", r"quote-stripping"), "ui --eval-file"),
    (("--click", "--screenshot"), (r"--click", r"--screenshot"), "ui --click & --screenshot"),
    (("--no-fallback-headless",), (r"--no-fallback-headless",), "ui --no-fallback-headless"),
    (("--navigate", "--window-size"), (r"--navigate", r"--window-size"), "ui --navigate & --window-size"),
    (("--viewports",), (r"--viewports",), "ui --viewports multi-viewport sweep"),
    (("arch-map",), (r"diagnose\.py\s+arch-map",), "arch-map"),
    (("--include-tests",), (r"--json", r"--full", r"--include-tests", r"--out"), "arch-map options"),
    (("diagnose.py run",), (r"diagnose\.py\s+run", r"zero-code runner"), "diagnose.py run"),
    (("--scaffold fastapi|flask|django|generic",), (r"--scaffold fastapi\|flask\|django\|generic", r"--clear"), "traces --scaffold and --clear"),
    (("diagnose.py traces",), (r"diagnose\.py\s+traces",), "diagnose.py traces"),
    (("cmd /c npx",), (r"cmd\s+/c\s+npx\s+-y",), "cmd /c npx -y"),
    (("git grep",), (r"git grep -n",), "git grep -n"),
    (("crlf/lf",), (r"crlf/lf",), "CRLF/LF preservation"),
    (("--no-capture-runtime",), (r"--no-capture-runtime", r"--eval-file"), "ui --no-capture-runtime opt-out"),
    (("- redirect", "workflow/model"), (r"- REDIRECT", r"transcript-audit"), "transcript-audit - REDIRECT"),
    (("schedule-while-subagent",), (r"schedule-while-subagent", r"transcript-audit"), "transcript-audit schedule-while-subagent"),
    (("suggested_grade_cap",), (r"suggested_grade_cap", r"plan_digest", r"transcript-audit"), "transcript-audit failure-based grade cap"),
    (("has_debug_retro",), (r"has_debug_retro", r"unescalated thrashing", r"transcript-audit"), "transcript-audit has_debug_retro tracking"),
    (("structured metric inspection",), (r"transcript-audit", r"--json"), "transcript-audit --json output"),
    (("tests --timeout", "exit code 124"), (r"diagnose\.py\s+tests", r"--timeout", r"124"), "diagnose.py tests --timeout 180s / exit 124"),
    (("diagnose.py debug-retro", "turn-end echo"), (r"debug-retro", r"DEBUG_RETRO\.md", r"LEARNING_SCAFFOLD\.md", r"Turn-End Echo"), "diagnose.py debug-retro artifacts & Turn-End Echo"),
    (("--plan, --learn, and --skill-learn",), (r"debug-retro", r"--plan", r"--learn", r"--skill-learn"), "diagnose.py debug-retro --plan / --learn / --skill-learn"),
    (("without manual path activations",), (r"without manual shell activation",), "Tests run without manual shell activation"),
    (("forwards test arguments cleanly",), (r"forwards test arguments cleanly to `unittest` or `pytest`",), "Forwards test args to unittest/pytest"),
    (("missing virtualenv",), (r"falling back cleanly to system python",), "Fallback to system Python when venv missing"),
    (("comma-separated defect ids",), (r"comma-separated defect ids, fingerprints, or rule ids",), "Comma-separated defect IDs/fingerprints/rules"),
    (("single root or multiple subpaths",), (r"Single root or multi-subpath", r"arch-map"), "arch-map single root or multiple subpaths"),
    (("changelog pr-description", "pr summary"), (r"pr-description", r"changelog"), "changelog pr-description command"),
    (("--base, --plan, and --recent",), (r"--base\s+--plan\s+--recent", r"pr-description"), "changelog pr-description flags"),
    (("structured markdown pr summary",), (r"pr-description", r"PR summary"), "changelog pr-description Markdown summary"),
    (("observations list", "observations pull"), (r"observations list", r"observations pull"), "observations list & pull"),
    (("brief --run-probes",), (r"brief --run-probes",), "brief --run-probes"),
    (("observations triage --missed-by", "observations resolve --commit"), (r"observations triage", r"--missed-by", r"observations resolve", r"--commit"), "observations triage & resolve"),
    (("--timeout guard",), (r"--timeout", r"180s", r"124"), "tests --timeout 180s / 124"),
    (("bug-class guards flag", "js runtime guard"), (r"SILENT_SHAPE_SKIP", r"JS_RAF_DPR_RESIZE", r"JS_VIDEO_SEEK_BEFORE_READY", r"diagnose\.py\s+scan"), "scan bug-class guards"),
    (("dual-key ids",), (r"dual-key", r"defect_catalog\.json"), "scan dual-key catalog persistence"),
    (("its spikes section", "spike ledger counts", "no spikes recorded"), (r"SPIKEs section", r"\.frontier/spikes", r"no SPIKEs recorded", r"stale"), "brief SPIKEs section"),
    (("max_message=4000",), (r"MAX_MESSAGE=4000",), "HUD MAX_MESSAGE=4000"),
    (("traces[] timelines",), (r"traces\[\]", r"add_trace", r"recording_id"), "HUD traces[] add_trace"),
    (("observation-connector-contract.md",), (r"observation-connector-contract\.md",), "HUD wire contract reference"),
    (("diagnose.py regress-audit",), (r"regress-audit", r"branch", r"base"), "regress-audit branch-vs-base"),
    (("detached git worktrees",), (r"worktrees?", r"eval parity", r"contract diff", r"budget delta"), "regress-audit worktree checks"),
    (("--test-cmd",), (r"--test-cmd", r"--no-tests", r"--timeout", r"--json"), "regress-audit flags & exit codes"),
    (("diagnose.py expose",), (r"diagnose\.py", r"`expose", r"shims?"), "expose PATH shims"),
    (("user bin dir",), (r"~/\.local/bin", r"EXPOSE_BIN_DIR", r"allowlist"), "expose bin dir & allowlist"),
    (("repo files and shell rc files",), (r"never edits repo files or shell rc files", r"marker-tagged", r"overwrites/removes"), "expose safety guarantees"),
    (("diagnose.py audit-brief",), (r"diagnose\.py\s+audit-brief", r"observations_by_kind", r"plan_portfolio"), "audit-brief baseline sections"),
    (("audit-brief.schema.json",), (r"--json", r"audit-brief\.schema\.json", r"--run-probes", r"--pull", r"--skip-audit"), "audit-brief flags & schema"),
    (("unavailable(reason)",), (r"UNAVAILABLE\(reason\)", r"\[UNVERIFIED\]", r"never reported as passes"), "audit-brief UNAVAILABLE semantics"),
    (("leak-scan with --staged",), (r"leak-scan", r"--staged", r"--range", r"--messages"), "leak-scan scopes"),
    (("commit:<sha> with a rule id",), (r"file:line", r"commit:<sha>", r"G<n>", r"never the private term"), "leak-scan hit format"),
    (("frontier_private_terms and",), (r"FRONTIER_PRIVATE_TERMS", r"private_terms\.txt", r"!term"), "leak-scan private list"),
    (("ci --root . --checks --base",), (r"--checks", r"--base", r"stacked PR"), "ci --checks --base stacked PR"),
    (("ci --root . --fast",), (r"--fast", r"ci_full\.json"), "ci --fast records ci_full.json"),
    (("leak-scan --pending",), (r"--pending", r"GIT_AUTHOR_\*", r"GIT_COMMITTER_\*"), "leak-scan --pending identity env"),
    (("--rewrite-kit .diagnostics/scrub",), (r"--rewrite-kit", r"--branches", r"current branch"), "leak-scan --rewrite-kit without --branches"),
    (("leak-scan --check-kit",), (r"--check-kit", r"commit counts", r"tip tree", r"git am"), "leak-scan --check-kit verification"),
    (("github old-sha caveat",), (r"author/committer identities", r"never printed", r"old-SHA caveat"), "leak-scan identities and old-SHA caveat"),
    (("observations verify-connector",), (r"verify-connector", r"stores nothing"), "observations verify-connector"),
    (("observations request-capture",), (r"request-capture", r"no_evict", r"409 shot_cap"), "observations request-capture shot_cap"),
    (("observations capture",), (r"capture", r"DevToolsActivePort", r"--debug-port"), "observations capture tier-4 CDP"),
    (("perf sample-stacks",), (r"perf sample-stacks", r"sys\._current_frames\(\)", r"hot call chains"), "perf sample-stacks"),
    (("perf db-audit",), (r"perf db-audit --db", r"EXPLAIN QUERY PLAN", r"SELECT.*WITH"), "perf db-audit"),
    (("observations attach-perf",), (r"observations attach-perf", r"perf_snapshot", r"redacted", r"capped at 8 KiB"), "observations attach-perf"),
    (("hud_perf.js",), (r"hud_perf\.js", r"opt-in", r"zero .* overhead while off", r"GET /api/diagnostics/perf"), "hud_perf.js Perf Monitor"),
]


def evaluate_expectation(text: str, expectation: str) -> tuple[bool, str]:
    """Check if skill documentation provides concrete evidence for an expectation."""
    exp_lower = expectation.lower()
    if "backend" in exp_lower and "route" in exp_lower:
        ok = bool(re.search(r"routes?|@app\.", text, re.I))
        return ok, f"Backend routes: {ok}"
    for triggers, patterns, label in _RULES:
        if any(t in exp_lower for t in triggers):
            ok = all(bool(re.search(p, text, re.I)) for p in patterns)
            return ok, f"{label}: {ok}"
    words = [w for w in re.findall(r"\b[a-zA-Z_]{4,}\b", exp_lower) if w not in {"with", "that", "from", "this", "then", "have"}]
    found = sum(1 for w in words if w in text.lower())
    return (found / max(len(words), 1)) >= 0.4, f"Generic keywords: {found}/{len(words)}"


class TestSystemDiagnosticsEvals(unittest.TestCase):
    """Test suite ensuring SKILL.md meets all evaluation requirements."""

    @classmethod
    def setUpClass(cls):
        cls.assertTrue(EVALS_FILE.exists(), f"Missing evals file at {EVALS_FILE}")
        cls.assertTrue(SKILL_MD.exists(), f"Missing SKILL.md at {SKILL_MD}")
        with open(EVALS_FILE, "r", encoding="utf-8") as f:
            cls.evals = json.load(f).get("evals", [])
        cls.router_text = SKILL_MD.read_text(encoding="utf-8")
        refs = [SKILL_DIR / "references" / n for n in ("observations.md", "run-state-and-guards.md", "cli-reference.md")]
        extra = [r.read_text(encoding="utf-8") for r in refs if r.is_file()]
        cls.skill_text = "\n".join([cls.router_text, *extra])

    def test_evals_json_structure(self):
        """Verify evals.json contains valid evaluation scenarios."""
        self.assertGreaterEqual(len(self.evals), 5)
        for e in self.evals:
            self.assertIn("id", e)
            self.assertIn("prompt", e)
            self.assertIn("expected_output", e)
            self.assertGreaterEqual(len(e.get("expectations", [])), 3)

    def test_trigger_evals_json_structure(self):
        """Verify trigger_eval.json exists and has balanced positive/negative queries."""
        tf = SKILL_DIR / "evals" / "trigger_eval.json"
        self.assertTrue(tf.is_file(), f"Missing trigger_eval.json at {tf}")
        items = json.loads(tf.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(items), 16)
        pos = [x for x in items if x.get("should_trigger") is True]
        neg = [x for x in items if x.get("should_trigger") is False]
        self.assertGreaterEqual(len(pos), 8)
        self.assertGreaterEqual(len(neg), 8)
        self.assertTrue(all(isinstance(x.get("query"), str) and x["query"].strip() for x in items))

    def test_skill_satisfies_all_eval_expectations(self):
        """Assert current SKILL.md satisfies 100% of expectations across all scenarios."""
        failures = [
            f"Eval {e['id']}: '{exp}' failed ({reason})"
            for e in self.evals
            for exp in e.get("expectations", [])
            for ok, reason in (evaluate_expectation(self.skill_text, exp),)
            if not ok
        ]
        self.assertEqual(len(failures), 0, "Regressions found in SKILL.md:\n" + "\n".join(failures))

    def test_line_count_modularity_budget(self):
        """Assert SKILL.md is under the 350-line target (500 hard ceiling)."""
        lines = len(self.router_text.splitlines())
        self.assertLessEqual(lines, 350, f"SKILL.md exceeds 350-line soft ceiling: {lines} lines")

    def test_zero_unmapped_generic_fallback_expectations(self):
        """Assert 100% of expectations in evals.json match explicit rules rather than generic keyword fallback."""
        generic_hits = [
            f"Eval {e['id']}: '{exp}' ({reason})"
            for e in self.evals
            for exp in e.get("expectations", [])
            for _, reason in (evaluate_expectation(self.skill_text, exp),)
            if reason.startswith("Generic keywords:")
        ]
        self.assertEqual(generic_hits, [], "Unmapped expectations falling back to generic keywords:\n" + "\n".join(generic_hits))

    def test_reference_links_resolve(self):
        """Verify all relative reference links in SKILL.md resolve to existing files."""
        refs = re.findall(r"\(\./(references/[^)#\s]+)", self.skill_text)
        self.assertGreaterEqual(len(refs), 1)
        for rel in refs:
            self.assertTrue((SKILL_DIR / rel).is_file(), f"Broken reference link in SKILL.md: {rel}")

    def test_evaluate_expectation_unit_positive_and_negative(self):
        """Verify evaluate_expectation correctly identifies matches and missing patterns."""
        mock_doc = "diagnose.py all 3-tier. Axiom 9 VERIFIED. --strict."
        self.assertTrue(evaluate_expectation(mock_doc, "Executes diagnose.py all 3-tier")[0])
        self.assertFalse(evaluate_expectation(mock_doc, "Executes diagnose.py container with --sync-check")[0])

    def test_session5_anchors_positive_and_negative(self):
        """Session 5 anchors match their own docs and do not fall through to `diagnose.py run`."""
        doc = "runs list, runs status <id>, runs tail <id> --lines N. DIAGNOSE_QUIET=1 (there is no `--quiet` flag)."
        ok, reason = evaluate_expectation(doc, "Uses the tracked-run ledger: diagnose.py runs list")
        self.assertTrue(ok)
        self.assertTrue(reason.startswith("runs list/status/tail"), reason)
        self.assertTrue(evaluate_expectation(doc, "Enables DIAGNOSE_QUIET=1 quiet runs")[0])
        self.assertFalse(evaluate_expectation(doc, "Names the ROUTER_BARE_DI_LOOKUP guard")[0])
        self.assertFalse(evaluate_expectation("DIAGNOSE_QUIET=1 or --quiet", "Uses DIAGNOSE_QUIET=1")[0])

    def test_sanitization_gate(self):
        """Verify committable SKILL.md has zero file-scheme URLs or OS user paths."""
        self.assertNotIn("file:" + "///", self.skill_text, "Forbidden file URI in SKILL.md")
        self.assertNotIn("C:\\" + "Users\\", self.skill_text, "Forbidden local absolute path in SKILL.md")
        self.assertNotIn("/" + "home/", self.skill_text, "Forbidden local absolute path in SKILL.md")

    def test_commit_hint_docs_never_teach_the_heredoc(self):
        """The commit contract has no paste step: no doc tells an agent to paste a `git commit -F` heredoc."""
        for bad in (r"paste-ready `git commit -F", r"paste its heredoc", r"Suggested Commit` generator"):
            self.assertIsNone(re.search(bad, self.skill_text, re.I), bad)
        positive = "Prints the message with its files line and the commit id line, no heredoc wrapper"
        self.assertFalse(evaluate_expectation("prints one git commit -F - <<'EOF' heredoc", positive)[0])


if __name__ == "__main__":
    unittest.main()
