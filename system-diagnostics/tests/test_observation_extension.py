"""`observations extension`: the build itself (no browser)."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_assets  # noqa: E402
import observation_extension as ext  # noqa: E402
import observation_token  # noqa: E402


class ExtensionBuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name).resolve()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "diagnose.py"), "observations", "extension", "--path", str(self.ws), *args],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def test_default_folder_is_git_ignored_and_complete(self):
        proc = self.run_cli("--json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = Path(json.loads(proc.stdout)["path"])
        self.assertEqual(out, self.ws / ".diagnostics" / "hud_extension")
        self.assertIn("*", (self.ws / ".diagnostics" / ".gitignore").read_text(encoding="utf-8").split())
        self.assertEqual({p.name for p in out.iterdir()}, set(ext.extension_files()))

    def test_rebuild_steps_name_the_folder_and_end_with_the_click(self):
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        last = proc.stdout.strip().splitlines()[-1]
        self.assertIn(str(self.ws / ".diagnostics" / "hud_extension"), last)
        self.assertTrue(last.endswith("then click the toolbar icon again."), last)

    def test_every_file_the_extension_names_is_built(self):
        files = ext.extension_files()
        named = set(re.findall(r"'([a-z_]+\.js)'", files["sw.js"])) | set(re.findall(r'src="([^"]+)"', files["options.html"]))
        manifest = json.loads(files["manifest.json"])
        named |= {manifest["background"]["service_worker"], manifest["options_ui"]["page"]}
        self.assertGreaterEqual(len(named), 7)
        self.assertEqual(named - set(files), set())

    def test_permissions_stay_minimal(self):
        manifest = json.loads(ext.extension_files()["manifest.json"])
        self.assertEqual(set(manifest["permissions"]), {"activeTab", "scripting", "storage"})
        self.assertEqual(manifest["host_permissions"], ["http://127.0.0.1/*", "http://localhost/*"])
        self.assertNotIn("content_scripts", manifest)

    def test_hud_bundle_is_unchanged(self):
        self.assertEqual(ext.extension_files()["hud.js"], observation_assets.hud_bundle())

    def test_token_header_matches_the_store(self):
        self.assertIn(f"TOKEN_HEADER: '{observation_token.HEADER}'", ext.extension_files()["settings.js"])

    def test_rebuild_updates_its_own_folder_but_refuses_another(self):
        out = self.ws / "out"
        self.assertEqual(ext.build(out)["version_name"], ext.build(out)["version_name"])
        other = self.ws / "other"
        other.mkdir()
        (other / "keep.txt").write_text("mine", encoding="utf-8")
        proc = self.run_cli("--out", str(other))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("already holds something else", proc.stdout)
        self.assertEqual([p.name for p in other.iterdir()], ["keep.txt"])


if __name__ == "__main__":
    unittest.main()
