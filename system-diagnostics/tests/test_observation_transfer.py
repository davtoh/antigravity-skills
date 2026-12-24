#!/usr/bin/env python3
"""Choosing what to export, import and pull (OBS-057)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _obs_stub as stub  # noqa: E402
import observation_projects as projects  # noqa: E402
import observation_routes as routes  # noqa: E402
import observation_store as store  # noqa: E402
from test_observation_projects import LOCAL, OTHER, STAGE, ProjectCase  # noqa: E402

JSON_H = {"Content-Type": "application/json"}


class TransferCase(ProjectCase):
    """`self.ws` holds two entries of Shop (one by rule, one by label) and two unsorted ones."""

    def setUp(self):
        super().setUp()
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.target = Path(td.name).resolve()
        self.a, self.b = self.add("by rule", LOCAL), self.add("by label", "", "/b")
        self.c, self.d = self.add("other site", OTHER), self.add("no site", "", "/b")
        projects.save_rules(self.ws, {LOCAL: "Shop"})
        self.label(self.ws, self.b, "Shop")

    def label(self, ws, obs_id, name):
        catalog = store.load_catalog(ws)
        next(e for e in catalog["observations"] if e["id"] == obs_id)["project"] = name
        store.save_catalog(ws, catalog)

    def call(self, method, path, query=(), body=None, ws=None):
        raw = b"" if body is None else json.dumps(body).encode("utf-8")
        status, _, out = routes.handle(method, path, urlencode(query), JSON_H, "127.0.0.1", raw, ws or self.ws, {routes.ENABLE_ENV: "1"})
        return status, json.loads(out)

    def exported(self, *query):
        status, body = self.call("GET", "/observations/export", query)
        self.assertEqual(status, 200, body)
        return sorted(e["id"] for e in body["observations"])

    def bundle(self):
        return self.call("GET", "/observations/export", [("site", "1")])[1]

    def send(self, bundle, *query, code=200):
        status, body = self.call("POST", "/observations/import", query, bundle, self.target)
        self.assertEqual(status, code, body)
        return body

    def stored(self, ws=None):
        """{message: project} of every entry."""
        ws = ws or self.target
        rules = projects.load_rules(ws)
        return {e["message"]: projects.project_of(e, rules) for e in store.load_catalog(ws)["observations"]}


def row(name, imported=0, updated=0, skipped=0):
    return {"name": name, "imported": imported, "updated": updated, "skipped": skipped}


class ExportRoute(TransferCase):
    def test_choices(self):
        for query, ids in (((), [self.a, self.b, self.c, self.d]), ((("project", "shop"),), [self.a, self.b]),
                           ((("project", "Unsorted"),), [self.c, self.d]), ((("page", "/b"),), [self.b, self.d]),
                           ((("project", "Shop"), ("page", "/b")), [self.b]), ((("id", self.d), ("id", self.a)), [self.a, self.d])):
            self.assertEqual(self.exported(*query), ids, query)

    def test_a_choice_is_never_widened_or_empty(self):
        for query in ((("project", "Shpo"),), (("project", "@site"), ("site", OTHER)), (("page", "/none"),), (("id", "OBS-999"),),
                      (("id", self.a), ("id", "OBS-999")), (("id", self.a), ("project", "Shop")), (("id", self.a), ("page", "/a")),
                      (("project", "Shop"), ("status", "dismissed"))):
            status, body = self.call("GET", "/observations/export", query)
            self.assertEqual((status, body.get("error")), (400, "invalid_record"), query)
        self.assertIn("Shop", self.call("GET", "/observations/export", [("project", "Shpo")])[1]["message"])  # names the known ones

    def test_names_only_when_asked(self):
        plain = json.dumps(self.call("GET", "/observations/export", [("project", "Shop")])[1])
        for secret in ("Shop", LOCAL):
            self.assertNotIn(secret, plain)
        named = {e["id"]: e.get("project") for e in self.bundle()["observations"]}
        self.assertEqual(named, {self.a: "Shop", self.b: "Shop", self.c: None, self.d: None})

    def test_a_damaged_rules_file_stops_only_what_needs_it(self):
        self.rules_file().write_text("{", encoding="utf-8")
        for query in ([("project", "Shop")], [("site", "1")]):
            status, body = self.call("GET", "/observations/export", query)
            self.assertEqual(status, 400, query)
            self.assertIn(projects.RULES_NAME, body["message"])
        self.assertEqual(len(self.exported()), 4)

    def test_a_client_can_tell_that_the_store_chooses(self):
        self.assertIs(self.call("GET", "/health")[1]["selective_transfer"], True)


class ImportRoute(TransferCase):
    def test_a_preview_counts_and_saves_nothing(self):
        said = self.send(self.bundle(), ("dry_run", "1"))
        self.assertEqual((said["dry_run"], said["imported"], said["projects"]), (True, 4, [row("Shop", 2), row("Unsorted", 2)]))
        self.assertFalse((self.target / ".diagnostics" / store.CATALOG_NAME).exists())
        self.send(self.bundle())
        path = self.target / ".diagnostics" / store.CATALOG_NAME
        before = path.read_bytes()
        store.patch_observation(self.ws, self.b, {"message": "edited"})
        said = self.send(self.bundle(), ("dry_run", "1"))
        self.assertEqual(said["projects"], [row("Shop", 0, 1, 1), row("Unsorted", 0, 0, 2)])
        self.assertEqual(path.read_bytes(), before)

    def test_only_the_picked_projects(self):
        preview = self.send(self.bundle(), ("dry_run", "1"), ("project", "shop"))
        said = self.send(self.bundle(), ("project", "shop"))
        self.assertEqual((said["projects"], said["imported"], said["total"]), ([row("Shop", 2)], 2, 2))
        self.assertEqual(said["projects"], preview["projects"])
        self.assertEqual(self.stored(), {"by rule": "Shop", "by label": "Shop"})
        said = self.send(self.bundle(), ("project", "Shop"), ("project", "Unsorted"))
        self.assertEqual((said["imported"], said["skipped"]), (2, 2))

    def test_a_project_that_the_file_does_not_have(self):
        said = self.send(self.bundle(), ("project", "Shop"), ("project", "typo"), code=400)
        self.assertIn("typo", said["message"])
        self.assertEqual(self.stored(), {})

    def test_an_entry_left_out_keeps_its_match(self):
        """Two records with one fingerprint: the picked one must not take the local entry of the other."""
        store.add_observation(self.target, {"kind": "note", "message": "twin", "page_path": "/a"})
        mine = store.load_catalog(self.target)["observations"][0]
        twin = {"kind": "note", "message": "twin", "page_path": "/a"}
        bundle = {"observations": [{**twin, "id": "OBS-010", "uid": "b" * 32, "project": "Tool"}, {**twin, "id": "OBS-011", "uid": mine["uid"]}]}
        preview = self.send(bundle, ("dry_run", "1"))
        self.assertEqual(preview["projects"], [row("Tool", 1), row("Unsorted", 0, 0, 1)])
        self.assertEqual(self.send(bundle, ("project", "Tool"))["projects"], [row("Tool", 1)])
        self.assertEqual(len(self.stored()), 1)  # same words, two entries
        self.assertEqual(len(store.load_catalog(self.target)["observations"]), 2)

    def test_labels_of_new_entries(self):
        store.add_observation(self.target, {"kind": "note", "message": "seed", "site": STAGE})
        projects.save_rules(self.target, {STAGE: "My shop"})
        notes = (("rule wins", STAGE, "Theirs"), ("known spelling", "", "MY SHOP"), ("new name", OTHER, " Tool "),
                 ("reserved", "", "all"), ("at", "", "@site"), ("long", "", "x" * 61), ("number", "", 7), ("none", "", None))
        self.send({"observations": [{"kind": "note", "message": m, "site": s, "project": p} for m, s, p in notes]})
        self.assertEqual(self.stored(), {"seed": "My shop", "rule wins": "My shop", "known spelling": "My shop", "new name": "Tool",
                                         "reserved": "Unsorted", "at": "Unsorted", "long": "Unsorted", "number": "Unsorted", "none": "Unsorted"})
        labels = {e["message"]: e.get("project") for e in store.load_catalog(self.target)["observations"]}
        self.assertIsNone(labels["rule wins"])  # a changed rule still moves it

    def test_an_entry_that_is_here_keeps_its_project(self):
        self.send(self.bundle())
        here = {e["message"]: e["id"] for e in store.load_catalog(self.target)["observations"]}
        self.label(self.target, here["by label"], "Mine")
        said = self.send(self.bundle(), ("dry_run", "1"))
        self.assertIn(row("Mine", 0, 0, 1), said["projects"])
        self.send(self.bundle())
        self.assertEqual(self.stored()["by label"], "Mine")

    def test_links_to_entries_left_out_are_reported(self):
        store.patch_observation(self.ws, self.a, {"related_ids": [self.b, self.c]})
        said = self.send(self.bundle(), ("project", "Shop"))
        self.assertEqual([d["link"] for d in said["dropped_links"]], [self.c])

    def test_a_damaged_rules_file_stops_it(self):
        store.add_observation(self.target, {"kind": "note", "message": "seed"})
        (self.target / ".diagnostics" / projects.RULES_NAME).write_text("{", encoding="utf-8")
        self.assertIn(projects.RULES_NAME, self.send(self.bundle(), code=400)["message"])
        self.assertEqual(len(store.load_catalog(self.target)["observations"]), 1)


class DamagedStore(TransferCase):
    """A catalog that cannot be read is refused and kept, never taken for an empty one."""

    def setUp(self):
        super().setUp()
        self.file = self.target / "in.json"
        self.file.write_text(json.dumps(self.bundle()), encoding="utf-8")
        self.catalog = self.ws / ".diagnostics" / store.CATALOG_NAME
        self.good = self.catalog.read_bytes()

    def damaged(self):
        """Damage the catalog in each way in turn, and check afterwards that the bytes are still there."""
        for bad in (self.good[:len(self.good) // 2], b"", b"[]", b'{"observations": 3}', b'{"observations": ["x"]}', b"\xff\xfe"):
            self.catalog.write_bytes(bad)
            with self.subTest(bad=bad[:30]):
                yield
                self.assertEqual(self.catalog.read_bytes(), bad)

    def test_the_commands_exit_2(self):
        out = self.target / "out.json"
        self.catalog.write_bytes(self.good[:len(self.good) // 2])
        for args in (("export", "--out", str(out)), ("import", str(self.file)), ("import", str(self.file), "--apply"), ("list",), ("show", self.a),
                     ("add", "--kind", "note", "--message", "x"), ("dismiss", self.a, "--reason", "x"), ("projects",), ("capture", self.a)):
            said = self.cli(*args, "--path", str(self.ws), code=2)
            self.assertIn("is damaged", said, args)
            self.assertNotIn("Traceback", said, args)
        self.assertFalse(out.exists())
        self.assertEqual(self.catalog.read_bytes(), self.good[:len(self.good) // 2])

    def test_the_routes_answer_400(self):
        raw = self.ws / ".diagnostics" / store.RAW_NAME
        log, note, one = raw.read_bytes(), {"kind": "note", "message": "x"}, f"/observations/{self.a}"
        calls = (("GET", "/observations/export"), ("POST", "/observations/import", (), {"observations": [note]}),
                 ("POST", "/observations/import", (("dry_run", "1"),), {"observations": [note]}), ("GET", "/observations"), ("GET", one),
                 ("PATCH", one, (), {"message": "x"}), ("DELETE", one), ("POST", "/observation", (), note),
                 ("POST", "/observation", (("dry_run", "1"),), note), ("GET", one + "/screenshot/1"))
        for _ in self.damaged():
            for call in calls:
                status, body = self.call(*call)
                self.assertEqual((status, body.get("error")), (400, "invalid_record"), call)
                self.assertIn(store.CATALOG_NAME, body["message"])
                self.assertNotIn(self.ws.as_posix(), body["message"])  # no folder names in an answer
        self.assertEqual(raw.read_bytes(), log)

    def test_a_missing_catalog_still_imports(self):
        self.catalog.unlink()
        self.assertIn("Saved", self.cli("import", str(self.file), "--apply", "--path", str(self.ws)))
        self.assertEqual(len(self.stored(self.ws)), 4)


class Command(TransferCase):
    def setUp(self):
        super().setUp()
        self.file = self.target / "out.json"

    def read(self):
        return sorted(e["id"] for e in json.loads(self.file.read_text(encoding="utf-8"))["observations"])

    def test_export(self):
        said = self.cli("export", "--out", str(self.file), "--project", "shop")
        self.assertIn("Exported 2 of 4 observations", said)
        self.assertEqual(self.read(), [self.a, self.b])
        self.assertNotIn("Shop", self.file.read_text(encoding="utf-8"))
        before = self.file.read_bytes()
        self.assertIn("exists", self.cli("export", "--out", str(self.file), code=2))
        self.assertEqual(self.file.read_bytes(), before)

    def test_export_by_id_page_and_with_names(self):
        for n, (args, ids) in enumerate(((("--page", "/b"), [self.b, self.d]), ((f"{self.a},{self.c}",), [self.a, self.c]),
                                         (("--with-site",), [self.a, self.b, self.c, self.d]))):
            self.file = self.target / f"{n}.json"
            self.cli("export", "--out", str(self.file), *args)
            self.assertEqual(self.read(), ids, args)
        self.assertIn(LOCAL, self.file.read_text(encoding="utf-8"))

    def test_export_refusals_leave_no_file(self):
        for args in (("--project", "typo"), ("OBS-999",), (self.a, "--project", "Shop"), ("--page", "/none")):
            self.cli("export", "--out", str(self.file), *args, code=2)
            self.assertFalse(self.file.exists(), args)
        self.cli("export", code=2)
        self.cli("export", "--out", str(self.target / "no" / "folder.json"), code=2)

    def test_import_previews_until_apply(self):
        self.cli("export", "--out", str(self.file), "--with-site")
        args = ("import", str(self.file), "--path", str(self.target))
        said = self.cli(*args)
        for line in ("Shop: 2 new, 0 updated, 0 skipped", "Unsorted: 2 new, 0 updated, 0 skipped"):
            self.assertIn(line, said.splitlines())
        self.assertIn("--apply", said)
        self.assertEqual(self.stored(), {})
        self.assertIn("Saved", self.cli(*args, "--project", "Shop", "--apply"))
        self.assertEqual(set(self.stored()), {"by rule", "by label"})
        data = json.loads(self.cli(*args, "--json"))
        self.assertEqual((data["applied"], data["imported"], data["skipped"]), (False, 2, 2))

    def test_import_refusals(self):
        self.file.write_text("{bad", encoding="utf-8")
        for args in ((), (str(self.file),), (str(self.target / "none.json"),), (str(self.file), str(self.file))):
            self.cli("import", *args, "--path", str(self.target), code=2)
        self.file.write_text('{"observations": [{"kind": "note", "message": "x"}]}', encoding="utf-8")
        self.assertIn("typo", self.cli("import", str(self.file), "--project", "typo", "--apply", "--path", str(self.target), code=2))
        self.assertEqual(self.stored(), {})

    def test_a_linked_store_is_read_but_written_only_with_path(self):
        self.cli("export", "--out", str(self.file))
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td).resolve()
            (repo / ".diagnostics").mkdir()
            (repo / ".diagnostics" / "observation_store").write_text(self.ws.as_posix() + "\n", encoding="utf-8")
            self.cli("export", "--out", str(repo / "linked.json"), cwd=repo)
            data = json.loads(self.cli("import", str(self.file), "--json", "--path", str(self.ws), cwd=repo))
            self.assertEqual((data["imported"], data["skipped"]), (0, 4))
            self.assertIn("0 new, 0 updated, 2 skipped", self.cli("import", str(self.file), cwd=repo))
            self.assertIn(f"--path {self.ws.as_posix()}", self.cli("import", str(self.file), "--apply", cwd=repo, code=2))


class Pull(TransferCase):
    def pull(self, url, *args, code=0):
        return self.cli("pull", "--url", url, "--path", str(self.target), *args, code=code)

    def test_one_project(self):
        with stub.StubServer(self.ws) as srv:
            self.assertIn("pulled 2 (new 2", self.pull(srv.url, "--project", "shop"))
            self.assertEqual(set(self.stored()), {"by rule", "by label"})
            self.assertIn("Shop", self.pull(srv.url, "--project", "typo", code=1))
            self.assertIn("pulled 4 (new 2", self.pull(srv.url))

    def test_an_older_source_stops_it(self):
        def older(method, rel, query, hdrs, body, default):
            if rel != "/observations":
                return None
            status, headers, raw = default()
            data = {k: v for k, v in json.loads(raw).items() if k not in ("project", "projects", "pages")}
            return status, headers, json.dumps(data).encode("utf-8")
        with stub.StubServer(self.ws, older) as srv:
            self.assertIn("older", self.pull(srv.url, "--project", "Shop", code=1))
        self.assertEqual(self.stored(), {})


if __name__ == "__main__":
    unittest.main()
