"""Automated unit and regression tests for contract_snapshot and surface_scanners.

Verifies detection of DOM ID parity, lost global exports, broken inline handlers,
route changes, script order, and optional tool discovery.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure skill root is in sys.path for clean import of scripts
_SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(_SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(_SKILL_ROOT))

from scripts.contract_snapshot import (
    cmd_inspect,
)
from scripts.contract_diff_engine import (
    CodebaseContract,
    diff_contracts,
    scope_baseline_to_target,
)
from scripts.smoke_test_generator import cmd_generate_smoke_test
from scripts.css_inspector import cmd_inspect_css
from scripts.auxiliary_tool_bridge import (
    _build_test_runner_command,
    cmd_audit_container,
    cmd_verify_ui,
    discover_optional_tools,
)
from scripts.surface_scanners import (
    scan_css_surface,
    scan_html_surface,
    scan_js_surface,
    scan_python_surface,
)


from unittest import mock  # noqa: E402

# Keep the suite off the host: never probe real localhost dev ports (macOS AirPlay answers on :5000).
_NO_PORT_PROBE = mock.patch.dict(os.environ, {"FRONTIER_NO_PORT_PROBE": "1"})


def setUpModule():
    _NO_PORT_PROBE.start()


def tearDownModule():
    _NO_PORT_PROBE.stop()


class TestSurfaceScanners(unittest.TestCase):
    def test_scan_html_surface(self):
        html = """
        <!DOCTYPE html>
        <html>
        <head>
          <link rel="stylesheet" href="/static/css/tokens.css">
          <link rel="stylesheet" href="/static/css/layout.css">
        </head>
        <body>
          <select id="cam-select" onchange="window.App.switchCamera(this.value)">
            <option value="1">Cam 1</option>
          </select>
          <button id="btn-save" onclick="saveData()">Save</button>
          <div class="modal" id="modal-edit"></div>
          <script src="/static/js/utils.js"></script>
          <script src="/static/js/app.js"></script>
        </body>
        </html>
        """
        surf = scan_html_surface(html)
        self.assertIn("cam-select", surf.ids)
        self.assertIn("cam-select", surf.selects)
        self.assertIn("btn-save", surf.buttons)
        self.assertIn("modal-edit", surf.modals)
        self.assertEqual(len(surf.inline_handlers), 2)
        self.assertEqual(surf.inline_handlers[0]["target"], "window.App.switchCamera")
        self.assertEqual(surf.script_srcs, ["/static/js/utils.js", "/static/js/app.js"])
        self.assertEqual(surf.stylesheet_hrefs, ["/static/css/tokens.css", "/static/css/layout.css"])

    def test_scan_js_surface(self):
        js = """
        const sel = document.getElementById('cam-select');
        const card = document.querySelector('#preview-card');
        window.App = { switchCamera: (id) => {} };
        window.showToast = (msg) => {};
        document.addEventListener('DOMContentLoaded', () => {});
        export function initModule() {}
        """
        surf = scan_js_surface(js)
        self.assertIn("cam-select", surf.queried_ids)
        self.assertIn("preview-card", surf.queried_ids)
        self.assertIn("App", surf.global_exports)
        self.assertIn("showToast", surf.global_exports)
        self.assertIn("DOMContentLoaded", surf.event_listeners)
        self.assertIn("initModule", surf.es_exports)

    def test_scan_js_surface_ignores_equality_comparisons_and_builtins(self):
        js = """
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        if (window.location.protocol == 'http:') {}
        if (window.activeUser !== null) {}
        window.location.href = '/login';
        window.document.title = 'Dashboard';
        window.localStorage.token = 'abc';
        window.App = { init: () => {} };
        window.VideoScrubber.onTabEnter = () => {};
        """
        surf = scan_js_surface(js)
        # Custom application exports must be preserved
        self.assertIn("App", surf.global_exports)
        self.assertIn("VideoScrubber.onTabEnter", surf.global_exports)
        # Equality checks and browser built-in properties must NEVER be captured as exports
        self.assertNotIn("location.protocol", surf.global_exports)
        self.assertNotIn("location.href", surf.global_exports)
        self.assertNotIn("document.title", surf.global_exports)
        self.assertNotIn("localStorage.token", surf.global_exports)
        self.assertNotIn("activeUser", surf.global_exports)

    def test_scan_python_surface(self):
        py = """
        from fastapi import APIRouter
        router = APIRouter()
        active_stream_manager = None

        @router.get("/api/cameras/{cam_id}")
        async def get_cam(cam_id: str):
            pass

        @router.route("/api/items", methods=["GET", "POST"])
        def handle_items():
            return []

        class CameraPool:
            def add_camera(self): pass
        """
        surf = scan_python_surface(py, rel_path="dashboard/routers/cameras.py")
        self.assertIn("CameraPool", surf.classes)
        self.assertIn("get_cam", surf.functions)
        self.assertIn("handle_items", surf.functions)
        self.assertIn("active_stream_manager", surf.mutable_globals)
        self.assertEqual(len(surf.routes), 3)

        # Check first route
        r0 = surf.routes[0]
        self.assertEqual(r0["method"], "GET")
        self.assertEqual(r0["path"], "/api/cameras/{cam_id}")
        self.assertEqual(r0["handler"], "get_cam")
        self.assertEqual(r0["file"], "dashboard/routers/cameras.py")
        self.assertIsInstance(r0["line"], int)

        # Check multi-method route
        methods = [r["method"] for r in surf.routes[1:]]
        self.assertIn("GET", methods)
        self.assertIn("POST", methods)
        self.assertEqual(surf.routes[1]["path"], "/api/items")
        self.assertEqual(surf.routes[1]["handler"], "handle_items")

    def test_scan_css_surface(self):
        css = """
        :root { --primary: #00ffcc; --radius: 8px; }
        .btn { color: red !important; }
        .card:fullscreen { background: black; }
        @keyframes pulse { 0% { opacity: 0; } }
        """
        surf = scan_css_surface(css)
        self.assertIn("--primary", surf.custom_properties)
        self.assertEqual(surf.important_count, 1)
        self.assertIn("pulse", surf.keyframes)
        self.assertEqual(len(surf.fullscreen_rules), 1)


class TestContractDiffEngine(unittest.TestCase):
    def test_diff_detects_missing_dom_ids(self):
        before = CodebaseContract(html_ids=["cam-select", "btn-save"])
        after = CodebaseContract(html_ids=["cam-select"], js_queried_ids=["cam-select", "btn-save", "ghost-element"])
        issues = diff_contracts(before, after)
        self.assertTrue(any("ghost-element" in iss for iss in issues))

    def test_diff_ignores_preexisting_unmapped_dom_ids(self):
        """Pre-existing unmapped JS queries present in baseline must not trigger false positive regression."""
        before = CodebaseContract(html_ids=["cam-1"], js_queried_ids=["cam-1", "legacy-dead-id"])
        after = CodebaseContract(html_ids=["cam-1"], js_queried_ids=["cam-1", "legacy-dead-id"])
        issues = diff_contracts(before, after)
        self.assertEqual(issues, [])

    def test_diff_detects_removed_html_id_when_queried_by_js(self):
        """If an HTML ID is deleted during refactoring while JS queries it, must trigger CRITICAL DOM."""
        before = CodebaseContract(html_ids=["cam-1", "player-box"], js_queried_ids=["player-box"])
        after = CodebaseContract(html_ids=["cam-1"], js_queried_ids=["player-box"])
        issues = diff_contracts(before, after)
        self.assertTrue(any("player-box" in iss for iss in issues))

    def test_diff_detects_lost_globals_and_selects(self):
        before = CodebaseContract(
            select_ids=["cam-select", "studio-cam-select"],
            js_global_exports=["App", "Studio", "showToast"]
        )
        after = CodebaseContract(
            select_ids=["cam-select"],
            js_global_exports=["Studio", "showToast"]
        )
        issues = diff_contracts(before, after)
        self.assertTrue(any("studio-cam-select" in iss for iss in issues))
        self.assertTrue(any("window.App" in iss for iss in issues))

    def test_diff_detects_lost_routes(self):
        before = CodebaseContract(python_routes=[{"method": "GET", "path": "/api/cameras"}])
        after = CodebaseContract(python_routes=[])
        issues = diff_contracts(before, after)
        self.assertTrue(any("/api/cameras" in iss for iss in issues))

    def test_diff_detects_css_important_creep(self):
        before = CodebaseContract(css_important_count=0)
        after = CodebaseContract(css_important_count=5)
        issues = diff_contracts(before, after)
        self.assertTrue(any("!important count increased" in iss for iss in issues))


class TestAuxiliaryInspectionTools(unittest.TestCase):
    def test_generate_smoke_test_scopes_root_and_excludes_ignored_dirs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            (base / ".git").mkdir()
            dashboard = base / "dashboard"
            dashboard.mkdir()
            (dashboard / "index.html").write_text('<select id="cam-sel"></select><div id="player"></div>', encoding="utf-8")
            (dashboard / "styles.css").write_text('.c { color: red !important; }', encoding="utf-8")

            out_test = base / "tests" / "test_refactor_contract.py"
            code = cmd_generate_smoke_test(dashboard, out_file=str(out_test))
            self.assertEqual(code, 0)
            self.assertTrue(out_test.exists())

            test_content = out_test.read_text(encoding="utf-8")
            self.assertIn("cam-sel", test_content)
            self.assertIn("dashboard", test_content)
            self.assertIn('".refactor"', test_content)
            self.assertIn('".venv"', test_content)

    def test_optional_tool_discovery_does_not_crash(self):
        tools = discover_optional_tools()
        self.assertIsInstance(tools, dict)

    def test_optional_tool_discovery_with_custom_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            diag_file = Path(tmp) / "diagnose.py"
            diag_file.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            with unittest.mock.patch.dict(os.environ, {"DIAGNOSE_PATH": str(diag_file)}):
                tools = discover_optional_tools()
                self.assertEqual(tools.get("diagnose"), str(diag_file))

    def test_inspect_show_routes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            (base / ".git").mkdir()
            sub = base / "api"
            sub.mkdir()
            (sub / "routes.py").write_text(
                'from fastapi import APIRouter\n'
                'router = APIRouter()\n'
                '@router.get("/status")\n'
                'def get_status():\n'
                '    return {"ok": True}\n',
                encoding="utf-8",
            )
            # Test default inspect
            code = cmd_inspect(sub, show_routes=False)
            self.assertEqual(code, 0)

            # Test inspect with show_routes
            code_all = cmd_inspect(sub, show_routes=True)
            self.assertEqual(code_all, 0)

    def test_discover_virtualenv(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            (base / ".git").mkdir()
            venv = base / ".venv"
            venv.mkdir()
            bin_dir = venv / ("Scripts" if sys.platform == "win32" else "bin")
            bin_dir.mkdir(parents=True)
            py_exe = bin_dir / ("python.exe" if sys.platform == "win32" else "python")
            py_exe.write_text("", encoding="utf-8")

            tools = discover_optional_tools(base)
            self.assertIn("virtualenv_python", tools)
            self.assertEqual(Path(tools["virtualenv_python"]).resolve(), py_exe.resolve())

    def test_inspect_css_file_and_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            css_dir = base / "css"
            css_dir.mkdir()
            css_file = css_dir / "tokens.css"
            css_file.write_text(
                '/* ==========================================================================\n'
                '   Theme Tokens\n'
                '   ========================================================================== */\n'
                '@import url("base.css");\n'
                ':root {\n'
                '  --primary: #00ffff;\n'
                '}\n'
                '.btn-bad {\n'
                '  color: red !important;\n'
                '}\n',
                encoding="utf-8",
            )
            # Test inspect single file
            code_file = cmd_inspect_css(css_file, show_all=True)
            self.assertEqual(code_file, 0)

            # Test inspect directory
            code_dir = cmd_inspect_css(css_dir, show_all=True)
            self.assertEqual(code_dir, 0)

            # Test strict mode on file with !important
            code_strict = cmd_inspect_css(css_file, strict=True)
            self.assertEqual(code_strict, 1)

    def test_verify_ui_and_docker_skipped_gracefully(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            # When tools are not present or URL not set, should skip gracefully with exit code 0
            code_ui = cmd_verify_ui(base, url="", strict=False)
            self.assertEqual(code_ui, 0)

            code_docker = cmd_audit_container(base, container="", workdir="/app")
            self.assertEqual(code_docker, 0)

    def test_scope_baseline_backend_only_suppresses_dom_false_positives(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            backend_dir = repo_root / "crm"
            backend_dir.mkdir()
            (backend_dir / "models.py").write_text("class Company: pass\n", encoding="utf-8")

            # Whole-repo baseline captured on root has frontend items
            full_baseline = CodebaseContract(
                html_ids=["id_country", "btn_save"],
                select_ids=["country_select"],
                js_global_exports=["Alpine", "Chart", "Waypoint"],
                python_routes=[{"method": "GET", "path": "/crm/companies", "file": "crm/views.py"}],
            )

            scoped = scope_baseline_to_target(full_baseline, backend_dir, repo_root)
            # DOM/JS should be suppressed because backend_dir has zero HTML/JS files
            self.assertEqual(scoped.html_ids, [])
            self.assertEqual(scoped.select_ids, [])
            self.assertEqual(scoped.js_global_exports, [])
            # Backend routes matching prefix must be preserved
            self.assertEqual(len(scoped.python_routes), 1)

    def test_diff_ignores_browser_globals_and_preexisting_unexported_handlers(self):
        # Baseline had pre-existing onclick="history.back()" and onload="brython()"
        before = CodebaseContract(
            inline_handlers=[
                {"event": "onclick", "target": "history.back"},
                {"event": "onload", "target": "brython"},
            ],
            js_global_exports=[],
        )
        # After refactor, same handlers exist and one more using standard location.reload()
        after = CodebaseContract(
            inline_handlers=[
                {"event": "onclick", "target": "history.back"},
                {"event": "onload", "target": "brython"},
                {"event": "onclick", "target": "location.reload"},
            ],
            js_global_exports=[],
        )
        issues = diff_contracts(before, after)
        # history and location are in BROWSER_GLOBALS, and brython was pre-existing unexported
        self.assertEqual(issues, [])

    def test_build_test_runner_command_pytest_strips_discover(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir)
            (target / "pyproject.toml").write_text("[tool.pytest]\n", encoding="utf-8")
            # When auto-detecting and clean_args starts with discover -> routes to unittest
            cmd_auto = _build_test_runner_command(target, "python", ["discover", "tests"], runner="auto")
            self.assertEqual(cmd_auto, ["python", "-m", "unittest", "discover", "tests"])

            # When explicit runner=pytest and clean_args includes discover -> strips discover
            cmd_pytest = _build_test_runner_command(target, "python", ["discover", "tests"], runner="pytest")
            self.assertEqual(cmd_pytest, ["python", "-m", "pytest", "tests"])


if __name__ == "__main__":
    unittest.main()
