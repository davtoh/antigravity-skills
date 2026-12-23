"""`brief`, `audit-brief` and `observations list|show` read the linked store; write commands never follow the link."""

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
FRONTIER = SCRIPTS.parents[1] / "frontier-architect" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_brief
import brief
import brief_compact
import observation_link as link
import observation_store as store

LINK_FILE = Path(".diagnostics") / "observation_store"


class _LinkCase(unittest.TestCase):
    """A repository and a sidecar folder, with no store linked through the real environment."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        base = Path(td.name).resolve()
        self.repo, self.sidecar = base / "repo", base / "side car"
        self.repo.mkdir()
        self.sidecar.mkdir()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FRONTIER_OBS_STORE", None)

    def link(self, text=None, encoding="utf-8"):
        path = self.repo / LINK_FILE
        path.parent.mkdir(exist_ok=True)
        path.write_text(str(self.sidecar) if text is None else text, encoding=encoding)

    def log(self, where, message, **extra):
        return store.add_observation(where, {"kind": "error", "page_path": "/p", "message": message, **extra})[0]

    def catalog(self, where):
        return (where / ".diagnostics" / store.CATALOG_NAME).read_bytes()

    def cli(self, *args):
        p = subprocess.run([sys.executable, str(SCRIPTS / "diagnose.py"), "observations", *args], cwd=self.repo,
                           capture_output=True, text=True, encoding="utf-8")
        return p.returncode, p.stdout, p.stderr


class ResolverTests(_LinkCase):
    def resolvers(self):
        yield "system-diagnostics", link.resolve_store
        if (FRONTIER / "plan_observations.py").is_file():
            with mock.patch.object(sys, "path", [*sys.path, str(FRONTIER)]):
                yield "frontier-architect", importlib.import_module("plan_observations").resolve_store

    def check(self, expected, source):
        for name, resolve in self.resolvers():
            with self.subTest(resolver=name):
                self.assertEqual(resolve(self.repo), (expected, source))

    def test_no_link_is_the_repository(self):
        self.check(self.repo, "")

    def test_link_file_skips_comments_and_blank_lines(self):
        self.link(f"\n# machine-local\n  {self.sidecar}  \nignored\n", encoding="utf-8-sig")
        self.check(self.sidecar, LINK_FILE.as_posix())

    def test_relative_link_starts_at_the_repository(self):
        self.link("../side car\n")
        self.check(self.sidecar, LINK_FILE.as_posix())

    def test_environment_wins_and_a_blank_one_does_not(self):
        self.link()
        os.environ["FRONTIER_OBS_STORE"] = str(self.repo / "other")
        self.check(self.repo / "other", "FRONTIER_OBS_STORE")
        os.environ["FRONTIER_OBS_STORE"] = "  "
        self.check(self.sidecar, LINK_FILE.as_posix())

    def test_link_file_with_only_comments_is_no_link(self):
        self.link("# nothing yet\n")
        self.check(self.repo, "")

    def test_utf16_link_file_raises(self):
        self.link(encoding="utf-16")
        for name, resolve in self.resolvers():
            with self.subTest(resolver=name), self.assertRaises(ValueError):
                resolve(self.repo)


class OpenStoreTests(_LinkCase):
    def test_every_unreadable_store_says_why_and_names_the_store(self):
        self.link()
        catalog = self.sidecar / ".diagnostics" / store.CATALOG_NAME
        with self.assertRaisesRegex(link.StoreLinkError, "side car.*observation_catalog.json"):
            link.open_store(self.repo)
        catalog.parent.mkdir()
        for content in ("{not json", "[]", "{}", '{"observations": 3}'):
            catalog.write_text(content, encoding="utf-8")
            with self.subTest(content=content), self.assertRaisesRegex(link.StoreLinkError, "side car"):
                link.open_store(self.repo)

    def test_missing_folder_and_bad_link_file(self):
        self.link(str(self.repo / "gone"))
        with self.assertRaisesRegex(link.StoreLinkError, "gone.*folder"):
            link.open_store(self.repo)
        self.link(encoding="utf-16")
        with self.assertRaisesRegex(link.StoreLinkError, "observation_store"):
            link.open_store(self.repo)

    def test_unlinked_repository_without_catalog_is_fine_and_writes_nothing(self):
        self.assertEqual(link.open_store(self.repo), (self.repo, ""))
        self.assertEqual(list(self.repo.iterdir()), [])


class BriefTests(_LinkCase):
    def section(self, report, key):
        return next(s for s in report["sections"] if s["key"] == key)

    def test_brief_and_audit_brief_read_and_name_the_linked_store(self):
        self.link()
        self.log(self.repo, "local only")
        self.log(self.sidecar, "from the sidecar")
        report = audit_brief.build(self.repo, skip_audit=True)
        for key in ("observations", "observations_by_kind"):
            self.assertIn(str(self.sidecar.as_posix()), self.section(report, key)["lines"][0])
        text = "\n".join(self.section(report, "observations")["lines"])
        self.assertIn("from the sidecar", text)
        self.assertNotIn("local only", text)
        self.assertEqual(self.section(report, "observations_by_kind")["data"], {"error": 1})

    def test_missing_store_is_unavailable_in_every_brief(self):
        self.log(self.repo, "local only")
        self.link(str(self.repo / "gone"))
        report = audit_brief.build(self.repo, skip_audit=True)
        for key in ("observations", "observations_by_kind"):
            found = self.section(report, key)
            self.assertEqual(found["status"], "unavailable", key)
            self.assertIn("gone", found["reason"])
        compact = next(ln for ln in brief_compact.build(self.repo).splitlines() if ln.startswith("obs:"))
        self.assertIn("UNAVAILABLE", compact)
        self.assertIn("gone", compact)

    def test_compact_names_the_linked_store_and_keeps_the_counts(self):
        self.link()
        self.log(self.sidecar, "x")
        compact = brief_compact.build(self.repo)
        self.assertIn(self.sidecar.as_posix(), compact)
        self.assertIn("Findings (1):", compact)

    def test_no_link_and_no_catalog_is_as_before(self):
        self.assertEqual(self.section(brief.build(self.repo), "observations")["lines"], ["No active observations."])

    def test_pull_says_it_saved_in_the_repository_not_in_the_linked_store(self):
        self.link()
        self.log(self.sidecar, "x")
        with mock.patch("observation_pull.pull", return_value={"added": 1}):
            lines = self.section(brief.build(self.repo, pull_url="http://127.0.0.1:9"), "observations")["lines"]
        self.assertIn("pull: {'added': 1}", lines[0])
        self.assertIn("not in the linked store", lines[1])


class CliReadTests(_LinkCase):
    def test_list_and_show_follow_the_link_and_name_it(self):
        self.link()
        self.log(self.sidecar, "from the sidecar")
        for args in (("list",), ("show", "OBS-001")):
            code, out, _ = self.cli(*args)
            self.assertEqual(code, 0)
            self.assertIn(self.sidecar.as_posix(), out.splitlines()[0])
            self.assertIn("from the sidecar", out)

    def test_json_stdout_is_unchanged_and_the_store_goes_to_stderr(self):
        self.link()
        self.log(self.sidecar, "from the sidecar")
        code, out, err = self.cli("list", "--json")
        self.assertEqual((code, [e["message"] for e in json.loads(out)]), (0, ["from the sidecar"]))
        self.assertIn(self.sidecar.as_posix(), err)

    def test_unreadable_store_exits_2(self):
        self.log(self.repo, "local only")
        self.link(str(self.repo / "gone"))
        for args in (("list",), ("list", "--json"), ("show", "OBS-001")):
            code, out, err = self.cli(*args)
            self.assertEqual(code, 2, args)
            self.assertIn("gone", out + err)
            self.assertNotIn("local only", out)

    def test_explicit_path_is_that_folder_and_mentions_the_link(self):
        self.link()
        self.log(self.repo, "local only")
        self.log(self.sidecar, "from the sidecar")
        code, out, err = self.cli("list", "--path", ".")
        self.assertEqual(code, 0)
        self.assertIn("local only", out)
        self.assertNotIn("from the sidecar", out)
        self.assertIn(self.sidecar.as_posix(), err)
        self.assertEqual(self.cli("list", "--path", str(self.sidecar))[2], "")

    def test_show_does_not_write_to_the_linked_store(self):
        self.link()
        self.log(self.sidecar, "recorded", recording_id="rec-1")
        catalog = json.loads(self.catalog(self.sidecar))
        catalog["observations"][0]["correlated_traces"] = ["TRC-KEPT"]
        (self.sidecar / ".diagnostics" / store.CATALOG_NAME).write_text(json.dumps(catalog), encoding="utf-8")
        before = self.catalog(self.sidecar)
        code, out, _ = self.cli("show", "OBS-001")
        self.assertEqual((code, self.catalog(self.sidecar)), (0, before))
        self.assertIn("TRC-KEPT", out)


class CliWriteTests(_LinkCase):
    def test_a_write_does_not_follow_the_link_and_names_the_path_to_use(self):
        self.link()
        self.log(self.sidecar, "from the sidecar")
        before = self.catalog(self.sidecar)
        perf = ("attach-perf", "OBS-001", "--perf-json", "{}")
        for args in (("triage", "OBS-001", "--root-cause", "x"), ("dismiss", "OBS-001", "--reason", "x"), perf):
            code, out, err = self.cli(*args)
            self.assertEqual(code, 1, out + err)
            self.assertIn(f"--path '{self.sidecar.as_posix()}'", out + err)
        self.assertEqual(self.catalog(self.sidecar), before)

    def test_the_path_it_names_works(self):
        self.link()
        self.log(self.sidecar, "from the sidecar")
        self.assertEqual(self.cli("triage", "OBS-001", "--root-cause", "x", "--path", str(self.sidecar))[0], 0)

    def test_add_says_it_was_saved_in_the_repository(self):
        self.link()
        self.log(self.sidecar, "from the sidecar")
        code, out, err = self.cli("add", "--kind", "note", "--message", "mine", "--json")
        self.assertEqual((code, json.loads(out)["id"]), (0, "OBS-001"))
        self.assertIn(self.sidecar.as_posix(), err)

    def test_not_found_without_a_link_is_as_before(self):
        code, out, err = self.cli("triage", "OBS-009", "--root-cause", "x")
        self.assertEqual((code, out, err), (1, "[diagnose observations triage] Error: 'OBS-009' not found\n", ""))


if __name__ == "__main__":
    unittest.main()
