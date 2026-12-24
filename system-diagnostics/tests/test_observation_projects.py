#!/usr/bin/env python3
"""Project labels from site rules and the list filters the store applies (OBS-055, OBS-056)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_projects as projects  # noqa: E402
import observation_queries as queries  # noqa: E402
import observation_routes as routes  # noqa: E402
import observation_store as store  # noqa: E402

LOCAL, STAGE, OTHER = "http://localhost:3000", "https://stage.example.test", "https://other.example.test"
# Also run against H.drawerUi.pageKey by the HUD tests, so both languages group pages the same way.
PAGE_KEYS = (("", "/"), (None, "/"), ("/", "/"), ("/a", "/a"), ("#live", "#live"), ("/#live", "#live"), ("/a#x", "/a#x"), ("/#", "#"))


class ProjectCase(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name).resolve()

    def add(self, message, site="", page="/a", **more):
        return store.add_observation(self.ws, {"kind": "note", "message": message, "site": site, "page_path": page, **more})[0]["id"]

    def get(self, **query):
        status, _, body = routes.handle("GET", "/observations", urlencode(query), {}, "127.0.0.1", workspace=self.ws, env={routes.ENABLE_ENV: "1"})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def ids(self, **query):
        return sorted(o["id"] for o in self.get(**query)["observations"])

    def cli(self, *args, cwd=None, code=0):
        env = {k: v for k, v in os.environ.items() if k != "FRONTIER_OBS_STORE"}
        res = subprocess.run([sys.executable, str(ROOT / "scripts" / "diagnose.py"), "observations", *args], cwd=cwd or self.ws, env=env,
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        return res.stdout + res.stderr

    def rules_file(self):
        return self.ws / ".diagnostics" / projects.RULES_NAME


class Rules(ProjectCase):
    def test_names(self):
        self.assertEqual(projects.clean_name("  My   app "), "My app")
        self.assertEqual(projects.clean_name("my APP", ["My app"]), "My app")
        self.assertEqual(projects.clean_name("unsorted"), projects.UNSORTED)
        for bad in ("", "  ", "ALL", "@site", "x" * 61, "a\x00b", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                projects.clean_name(bad)

    def test_label_wins_over_the_rule_and_no_rule_is_unsorted(self):
        rules = {LOCAL: "My app"}
        for entry, expected in (({"site": LOCAL}, "My app"), ({"site": LOCAL, "project": "Tool"}, "Tool"),
                                ({"site": OTHER}, "Unsorted"), ({}, "Unsorted"), ({"site": None, "project": None}, "Unsorted")):
            self.assertEqual(projects.project_of(entry, rules), expected, entry)

    def test_a_damaged_file_is_an_error(self):
        self.add("one")
        for text in ("{", "[]", '{"rules": []}', '{"rules": {"not a site": "x"}}', '{"rules": {"%s": "all"}}' % LOCAL):
            self.rules_file().write_text(text, encoding="utf-8")
            with self.assertRaises(projects.RulesError, msg=text):
                projects.load_rules(self.ws)

    def test_page_key(self):
        for path, key in PAGE_KEYS:
            self.assertEqual(queries.page_key(path), key, path)


class Route(ProjectCase):
    def setUp(self):
        super().setUp()
        self.a, self.b = self.add("local", LOCAL), self.add("stage", STAGE, "/b")
        self.c, self.d = self.add("other", OTHER, "/c"), self.add("no site", "", "/#tab")
        projects.save_rules(self.ws, {LOCAL: "My app", STAGE: "My app"})

    def test_no_filter_is_everything_with_the_choices(self):
        body = self.get()
        self.assertEqual((body["total"], body["project"]), (4, ""))
        self.assertEqual(body["projects"], [{"name": "My app", "count": 2}, {"name": "Unsorted", "count": 2}])
        self.assertEqual(body["pages"], ["#tab", "/a", "/b", "/c"])
        self.assertEqual({o["id"]: o["project"] for o in body["observations"]},
                         {self.a: "My app", self.b: "My app", self.c: "Unsorted", self.d: "Unsorted"})

    def test_project_filter(self):
        body = self.get(project="my app")
        self.assertEqual((self.ids(project="my app"), body["project"], body["total"], body["pages"]), ([self.a, self.b], "My app", 2, ["/a", "/b"]))
        self.assertEqual(len(body["projects"]), 2)  # the other choices stay
        self.assertEqual(self.ids(project="Unsorted"), [self.c, self.d])
        self.assertEqual(self.ids(project="nobody"), [])

    def test_project_of_the_page(self):
        self.assertEqual((self.get(project="@site", site=STAGE)["project"], self.ids(project="@site", site=STAGE)), ("My app", [self.a, self.b]))
        for site in (OTHER, "", "null"):  # no rule: everything
            self.assertEqual((self.get(project="@site", site=site)["project"], len(self.ids(project="@site", site=site))), ("", 4), site)

    def test_page_and_text(self):
        self.assertEqual(self.ids(page="#tab"), [self.d])
        self.assertEqual(self.ids(page="/b", project="Unsorted"), [])
        picked = self.add("x", LOCAL, "/z", elements=[{"selector": "#first"}, {"selector": "#Second"}])
        for text, expected in (("LOCAL", [self.a]), (self.b.lower(), [self.b]), ("/c", [self.c]), (" #second ", [picked]), ("zzz", [])):
            self.assertEqual(self.ids(q=text), expected, text)

    def test_an_old_entry_is_found(self):
        for i in range(60):
            self.add(f"newer {i}", OTHER, "/new")
        for query in ({"q": "local"}, {"page": "/a"}, {"project": "My app", "q": "local"}):
            body = self.get(limit=5, **query)
            self.assertEqual(([o["id"] for o in body["observations"]], body["total"], body["truncated"]), ([self.a], 1, False), query)

    def test_a_damaged_rules_file_does_not_hide_the_list(self):
        self.rules_file().write_text("{", encoding="utf-8")
        body = self.get(project="@site", site=LOCAL)
        self.assertEqual((body["total"], body["project"]), (4, ""))
        self.assertIn(projects.RULES_NAME, body["projects_error"])
        self.rules_file().unlink()
        self.assertNotIn("projects_error", self.get())

    def test_the_project_stays_private_and_local(self):
        self.cli("projects", "--project", "Secret", self.d, "--apply")
        self.assertNotIn("Secret", json.dumps(store.export_observations(self.ws)))
        bundle = store.export_observations(self.ws, include_site=True)
        self.assertIn("Secret", json.dumps(bundle))
        store.import_observations(self.ws, bundle)  # our own entries: the label stays
        self.assertEqual(self.ids(project="Secret"), [self.d])
        with tempfile.TemporaryDirectory() as other:
            store.import_observations(Path(other).resolve(), bundle)
            self.assertEqual([e.get("project") for e in store.load_catalog(Path(other).resolve())["observations"]].count("Secret"), 1)  # OBS-057
        store.patch_observation(self.ws, self.a, {"project": "Hacked"})
        store.add_observation(self.ws, {"kind": "note", "message": "p", "project": "Hacked"})
        self.assertEqual(self.ids(project="Hacked"), [])


class Command(ProjectCase):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = self.add("one", LOCAL), self.add("two", LOCAL, "/b"), self.add("three", "", "/b")

    def project(self, obs_id):
        return projects.project_of(store.get_observation(self.ws, obs_id), projects.load_rules(self.ws))

    def test_rule_preview_then_apply_then_remove(self):
        said = self.cli("projects", "--project", "My app", "--site", LOCAL + "/x?y=1")
        self.assertIn(f"{LOCAL}: Unsorted -> My app (2 entries)", said)
        self.assertIn("--apply", said)
        self.assertFalse(self.rules_file().exists())
        self.cli("projects", "--project", "My app", "--site", LOCAL, "--site", STAGE, "--apply")
        self.assertEqual(projects.load_rules(self.ws), {LOCAL: "My app", STAGE: "My app"})
        self.assertEqual([self.project(i) for i in (self.a, self.b, self.c)], ["My app", "My app", "Unsorted"])
        self.assertIn("Nothing to change", self.cli("projects", "--project", "my app", "--site", LOCAL, "--apply"))
        self.cli("projects", "--project", "Unsorted", "--site", LOCAL, "--apply")
        self.assertEqual(projects.load_rules(self.ws), {STAGE: "My app"})

    def test_label_by_id_and_page(self):
        self.cli("projects", "--project", "My app", "--site", LOCAL, "--apply")
        said = self.cli("projects", "--project", "Tool", "--page", "/b")
        self.assertIn(f"My app -> Tool: {self.b}", said)
        self.assertIn(f"Unsorted -> Tool: {self.c}", said)
        self.assertEqual(self.project(self.c), "Unsorted")
        self.cli("projects", "--project", "Tool", "--page", "/b", "--apply")
        self.assertEqual([self.project(i) for i in (self.a, self.b, self.c)], ["My app", "Tool", "Tool"])
        self.assertIn("1 with its own label", self.cli("projects", "--project", "Next", "--site", LOCAL))
        self.assertIn(f"Tool -> My app: {self.b}", self.cli("projects", "--project", "unsorted", self.b, "--apply"))  # back to its rule
        self.assertNotIn("project", store.get_observation(self.ws, self.b))

    def test_an_unknown_id_changes_nothing(self):
        self.assertIn("OBS-999", self.cli("projects", "--project", "Tool", f"{self.a},OBS-999", "--apply", code=1))
        self.assertEqual(self.project(self.a), "Unsorted")

    def test_bad_requests(self):
        for args in (("--site", LOCAL), ("--project", "x"), ("--project", "all", "--site", LOCAL), ("--project", "x", "--site", "nope"),
                     ("--project", "x", "--site", LOCAL, self.a), ("--apply",)):
            self.cli("projects", *args, code=2)

    def test_a_damaged_file_is_kept(self):
        self.rules_file().write_text("{", encoding="utf-8")
        self.assertIn(projects.RULES_NAME, self.cli("projects", "--project", "x", "--site", LOCAL, "--apply", code=2))
        self.assertEqual(self.rules_file().read_text(encoding="utf-8"), "{")
        self.cli("list")

    def test_listing(self):
        self.cli("projects", "--project", "My app", "--site", STAGE, "--apply")
        said = self.cli("projects")
        for line in ("My app: 0 active, 0 in all", f"  {STAGE}", "Unsorted: 3 active, 3 in all", f"  no rule for {LOCAL}: 2", "  no site: 1"):
            self.assertIn(line, said.splitlines())
        data = json.loads(self.cli("projects", "--json"))
        self.assertEqual(data["rules"], {STAGE: "My app"})

    def test_list_filters(self):
        self.cli("projects", "--project", "My app", "--site", LOCAL, "--apply")
        for args, ids in ((("--project", "my app"), [self.b, self.a]), (("--page", "/b"), [self.c, self.b]), (("--search", "THREE"), [self.c])):
            self.assertEqual([line.split()[0] for line in self.cli("list", *args).splitlines()], ids, args)
        self.assertIn("My app", self.cli("list", "--project", "typo", code=2))  # names the known ones

    def test_a_linked_store_is_read_but_written_only_with_path(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td).resolve()
            (repo / ".diagnostics").mkdir()
            (repo / ".diagnostics" / "observation_store").write_text(self.ws.as_posix() + "\n", encoding="utf-8")
            args = ("projects", "--project", "My app", "--site", LOCAL)
            self.assertIn("(2 entries)", self.cli(*args, cwd=repo))
            self.assertIn(f"--path {self.ws.as_posix()}", self.cli(*args, "--apply", cwd=repo, code=2))
            self.assertFalse(self.rules_file().exists())
            self.cli(*args, "--apply", "--path", str(self.ws), cwd=repo)
        self.assertEqual(self.project(self.a), "My app")


if __name__ == "__main__":
    unittest.main()
