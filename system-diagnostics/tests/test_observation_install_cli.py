import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DIAGNOSE = str(Path(__file__).resolve().parent.parent / "scripts" / "diagnose.py")


class ObservationInstallCliTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def run_cli(self, *args):
        p = subprocess.run(
            [sys.executable, DIAGNOSE, "observations", "install", "--path", str(self.ws), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return p.returncode, p.stdout, p.stderr

    def _make_django_repo(self, with_gitignore=False):
        (self.ws / "manage.py").write_text(
            "import os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproj.settings')\n",
            encoding="utf-8",
        )
        pkg = self.ws / "myproj"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "settings.py").write_text("ROOT_URLCONF = 'myproj.urls'\n", encoding="utf-8")
        if with_gitignore:
            (self.ws / ".gitignore").write_text(".venv/\n.diagnostics/\n", encoding="utf-8")

    def test_django_autodetect_dry_run_creates_no_files(self):
        self._make_django_repo(with_gitignore=False)
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("Dry-run install plan (django, confidence=high)", out)
        self.assertIn("myproj/diagnostic_bridge.py", out)
        self.assertIn("get_diagnostics_urlpatterns", out)
        self.assertIn("verify-connector", out)
        self.assertIn(".diagnostics/", out)
        self.assertFalse((self.ws / "myproj" / "diagnostic_bridge.py").exists())
        self.assertFalse((self.ws / ".gitignore").exists())

    def test_django_write_and_json_shape(self):
        self._make_django_repo(with_gitignore=True)
        code, out, _ = self.run_cli("--write", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["framework"], "django")
        self.assertEqual(data["dest"], "myproj")
        self.assertEqual(data["target_file"], "myproj/diagnostic_bridge.py")
        self.assertEqual(data["mode"], "write")
        self.assertTrue(data["written"])
        self.assertTrue(data["gitignore"]["ignores_diagnostics"])
        self.assertEqual(data["warnings"], [])
        self.assertIn("verify-connector", data["verify_command"])
        bridge = self.ws / "myproj" / "diagnostic_bridge.py"
        self.assertTrue(bridge.is_file())
        src = bridge.read_text(encoding="utf-8")
        ast.parse(src)
        self.assertIn("@csrf_exempt", src)
        self.assertIn("get_diagnostics_urlpatterns", src)

    def test_fastapi_autodetect(self):
        (self.ws / "requirements.txt").write_text("fastapi>=0.110\nuvicorn\n", encoding="utf-8")
        (self.ws / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")
        code, out, _ = self.run_cli("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["framework"], "fastapi")
        self.assertEqual(data["detected"]["confidence"], "high")
        self.assertEqual(data["dest"], "services")
        self.assertEqual(data["mode"], "dry-run")
        self.assertFalse(data["written"])
        self.assertFalse((self.ws / "services" / "diagnostic_bridge.py").exists())

    def test_flask_autodetect(self):
        (self.ws / "pyproject.toml").write_text('[project]\ndependencies = ["flask>=3.0"]\n', encoding="utf-8")
        (self.ws / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n", encoding="utf-8")
        code, out, _ = self.run_cli("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["framework"], "flask")
        self.assertEqual(data["detected"]["confidence"], "high")

    def test_empty_repo_falls_back_to_generic_with_warning(self):
        code, out, _ = self.run_cli("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["framework"], "generic")
        self.assertEqual(data["detected"]["confidence"], "low")
        self.assertTrue(any("--framework" in w for w in data["warnings"]))
        self.assertTrue(any(".diagnostics/" in w for w in data["warnings"]))

    def test_existing_file_protection_and_force_overwrite(self):
        (self.ws / "services").mkdir()
        bridge = self.ws / "services" / "diagnostic_bridge.py"
        bridge.write_text("# sentinel\n", encoding="utf-8")

        code, out, _ = self.run_cli("--framework", "fastapi", "--write", "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["written"])
        self.assertTrue(data["target_exists"])
        self.assertIn("--force", data["error"])
        self.assertEqual(bridge.read_text(encoding="utf-8"), "# sentinel\n")

        code2, out2, _ = self.run_cli("--framework", "fastapi", "--write", "--force")
        self.assertEqual(code2, 0)
        self.assertIn("Installed (fastapi", out2)
        self.assertNotEqual(bridge.read_text(encoding="utf-8"), "# sentinel\n")
        self.assertIn("register_observation_routes", bridge.read_text(encoding="utf-8"))

    def test_gitignore_missing_diagnostics_warns_without_mutating(self):
        gi = self.ws / ".gitignore"
        gi.write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
        code, out, _ = self.run_cli("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data["gitignore"]["exists"])
        self.assertFalse(data["gitignore"]["ignores_diagnostics"])
        self.assertTrue(any(".diagnostics/" in w for w in data["warnings"]))
        self.assertEqual(gi.read_text(encoding="utf-8"), "__pycache__/\n*.pyc\n")

    def test_invalid_dest_and_missing_workspace_rejected(self):
        code, out, _ = self.run_cli("--dest", "../escape", "--write")
        self.assertEqual(code, 2)
        self.assertIn("invalid --dest", out)

        missing = self.ws / "does_not_exist"
        p = subprocess.run(
            [sys.executable, DIAGNOSE, "observations", "install", "--path", str(missing)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(p.returncode, 2)
        self.assertIn("does not exist", p.stdout)

    def test_vendor_dry_run_and_write_creates_self_contained_bundle(self):
        self._make_django_repo(with_gitignore=True)
        dry_code, dry_out, _ = self.run_cli("--vendor", "--json")
        self.assertEqual(dry_code, 0)
        dry_data = json.loads(dry_out)
        self.assertTrue(dry_data["vendor"])
        self.assertEqual(dry_data["vendor_dir"], "myproj/_diagnostics_vendor")
        self.assertGreater(dry_data["vendored_counts"]["scripts"], 0)
        self.assertGreater(dry_data["vendored_counts"]["assets"], 0)
        self.assertFalse((self.ws / "myproj" / "_diagnostics_vendor").exists())

        code, out, _ = self.run_cli("--vendor", "--write", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data["written"])
        vendor_root = self.ws / "myproj" / "_diagnostics_vendor"
        self.assertTrue((vendor_root / "scripts" / "observation_routes.py").is_file())
        self.assertTrue((vendor_root / "scripts" / "observation_assets.py").is_file())
        self.assertTrue((vendor_root / "assets" / "hud_core.js").is_file())
        readme = (vendor_root / "README.md").read_text(encoding="utf-8")
        self.assertIn("system-diagnostics", readme)
        self.assertIn("--vendor --write --force", readme)
        bridge_src = (self.ws / "myproj" / "diagnostic_bridge.py").read_text(encoding="utf-8")
        self.assertIn('here.parent / "_diagnostics_vendor"', bridge_src)
        self.assertLess(bridge_src.index("SYSTEM_DIAGNOSTICS_DIR"), bridge_src.index("_diagnostics_vendor"))

        # Verify the vendored runtime handles a health check cleanly with zero external skill path.
        probe = (
            "import sys, os; from pathlib import Path; "
            f"sys.path.insert(0, {str(vendor_root / 'scripts')!r}); "
            "os.environ['FRONTIER_DEBUG_OBSERVATIONS'] = '1'; "
            "import observation_routes, observation_assets; "
            f"st, hdr, body = observation_routes.handle('GET', '/health', '', {{}}, '127.0.0.1', b'', Path({str(self.ws)!r})); "
            "assert st == 200 and hdr.get('X-Diagnostics-Contract') == '1', (st, hdr, body); "
            "assert 'hud_core' not in '' and len(observation_assets.hud_bundle()) > 1000"
        )
        run_probe = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True)
        self.assertEqual(run_probe.returncode, 0, msg=run_probe.stderr)

        # Existing _diagnostics_vendor/ refuses overwrite without --force.
        (self.ws / "myproj" / "diagnostic_bridge.py").unlink()
        refuse_code, refuse_out, _ = self.run_cli("--vendor", "--write", "--json")
        self.assertEqual(refuse_code, 1)
        self.assertIn("--force", json.loads(refuse_out)["error"])


if __name__ == "__main__":
    unittest.main()
