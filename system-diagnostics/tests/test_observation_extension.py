"""`observations extension`: the build itself (no browser), and how the loaded build is compared with the store's."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import _extension_page as fixture  # noqa: E402
import observation_assets  # noqa: E402
import observation_extension as ext  # noqa: E402
import observation_token  # noqa: E402
from _cdp_page import stop_servers  # noqa: E402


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

    def test_build_hash_is_in_the_manifest_and_follows_every_source(self):
        """OBS-059: the service worker reads its own build from ``version_name``."""
        build = ext.extension_build()
        self.assertRegex(build, r"^[0-9a-f]{8}$")
        self.assertTrue(json.loads(ext.extension_files()["manifest.json"])["version_name"].endswith(f" ({build})"))
        source = self.ws / "extension"
        shutil.copytree(ext.SOURCE_DIR, source)
        with mock.patch.object(ext, "SOURCE_DIR", source):
            self.assertEqual(ext.extension_build(), build)
            readme = source / ext.README_FILE
            readme.write_text(readme.read_text(encoding="utf-8") + "\nExtra note.\n", encoding="utf-8")
            self.assertEqual(ext.extension_build(), build, "README edits must not invalidate the build hash")
            for name in ("sw.js", "tap_main.js", "manifest.json"):
                before, path = ext.extension_build(), source / name
                text = path.read_text(encoding="utf-8")
                path.write_text(text.replace("Frontier Debug HUD", "Other HUD") if name == "manifest.json" else text + "\n// new\n", encoding="utf-8")
                self.assertNotEqual(ext.extension_build(), before, name)

    def test_readme_documents_build_version_setup_and_modes(self):
        proc = self.run_cli("--json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        built = json.loads(proc.stdout)
        readme = (Path(built["path"]) / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"> Built version: `{built['version_name']}`", readme)
        for section in ("## Install & Run", "## Toolbar Badge States", "## HUD Modes & Controls",
                        "## Scenario Combinations Matrix", "request-capture", "FRONTIER_DEBUG_OBSERVATIONS=1"):
            self.assertIn(section, readme)

    def test_a_build_elsewhere_names_the_one_in_the_default_folder(self):
        elsewhere = ("--out", str(self.ws / "out"))
        self.assertNotIn("Another build", self.run_cli(*elsewhere).stdout)
        self.assertNotIn("Another build", self.run_cli().stdout)
        said = self.run_cli(*elsewhere).stdout
        self.assertIn(f"Another build exists: {self.ws / '.diagnostics' / 'hud_extension'}", said)
        self.assertIn(ext.extension_build(), said.split("Another build exists")[1])
        self.assertEqual(json.loads(self.run_cli(*elsewhere, "--json").stdout)["other_build"]["path"],
                         str(self.ws / ".diagnostics" / "hud_extension"))


class ExtensionBuildCheckTests(fixture.ExtensionCase):
    """OBS-059, in a real browser: turning the HUD on compares the loaded build with the store's."""

    def status_after_turn_on(self, path, **build):
        with mock.patch.object(ext, "extension_build", **build):
            page, tab = self.open_with_hud(path)  # returns after the comparison
            self.assertEqual(self.badge(tab)[0], "on", "the HUD starts either way")
            return self.hud(page, "return H.panelEl.querySelector('[data-a=status]').textContent;")

    def test_a_different_build_says_what_to_do(self):
        said = self.status_after_turn_on("/strict?old", return_value="0badc0de")
        for part in ("0badc0de", "observations extension", "press Reload", "reload this tab"):
            self.assertIn(part, said)

    def test_same_build_or_no_build_says_nothing(self):
        for name, build in (("same", {"return_value": ext.extension_build()}), ("none", {"side_effect": OSError("no sources")})):
            self.assertNotIn("build", self.status_after_turn_on(f"/strict?{name}", **build), name)

    def test_a_store_that_is_down_does_not_stop_the_hud(self):
        dead, address = fixture.serve(fixture.QuietHandler)
        stop_servers(dead)
        self.configure(address, "")
        self.assertNotIn("build", self.status_after_turn_on("/strict?down", return_value="0badc0de"))


if __name__ == "__main__":
    unittest.main()
