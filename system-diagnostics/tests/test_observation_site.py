#!/usr/bin/env python3
"""An observation knows its site (OBS-054): store, lookup, import, pull and export rules."""

import argparse
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import _obs_stub as stub
import observation_cli as cli
import observation_pull as pull
import observation_routes as routes
import observation_site as site
import observation_store as store

A, B = "https://a.example.test", "https://b.example.test"
ENV_ON = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}


class SiteBase(unittest.TestCase):
    def setUp(self):
        self.ws = self.new_ws()

    def new_ws(self):
        ws = Path(tempfile.mkdtemp(prefix="obs_site_")).resolve()
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        return ws

    def add(self, where=None, ws=None, **kw):
        raw = {"kind": "note", "message": "same note", "page_path": "/courses", **kw}
        if where is not None:
            raw["site"] = where
        return store.add_observation(ws or self.ws, raw)

    def entries(self, ws=None):
        return store.load_catalog(ws or self.ws)["observations"]

    def sites(self, ws=None):
        return sorted(e.get("site") or "" for e in self.entries(ws))

    def forget_sites(self, ws=None):
        """Rewrite a store the way catalogs looked before `site` existed."""
        cat = store.load_catalog(ws or self.ws)
        for e in cat["observations"]:
            e.pop("site", None)
        store.save_catalog(ws or self.ws, cat)

    def call(self, method, path, query="", payload=None):
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        status, _, out = routes.handle(
            method, path, query, {"Content-Type": "application/json"}, "127.0.0.1", body, self.ws, ENV_ON)
        return status, json.loads(out)


class TestCleanSite(unittest.TestCase):
    def test_only_scheme_host_and_port_are_kept(self):
        for raw, want in (
            ("https://Host.example.test:443/x?y#z", "https://host.example.test"),
            ("http://host.example.test:80", "http://host.example.test"),
            ("http://host.example.test:443", "http://host.example.test:443"),
            ("HTTP://localhost:8000/", "http://localhost:8000"),
            ("https://user:secret@host.example.test/x", "https://host.example.test"),
            ("http://[::1]:8000/x", "http://[::1]:8000"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(site.clean_site(raw), want)

    def test_opaque_or_malformed_is_unknown(self):
        for raw in (None, "", "null", "file:///tmp/x.html", "host.example.test", "https://", "https://h:99999", "https://h:x",
                    "https://a b", "http://[::1", "https://a.example.test\\@b.example.test", 7, ["https://h"], {"a": 1},
                    "https://" + "a" * 300):
            with self.subTest(raw=raw):
                self.assertEqual(site.clean_site(raw), "")


class TestStore(SiteBase):
    def test_two_known_sites_are_two_entries(self):
        first, second = self.add(A), self.add(B)
        self.assertEqual((first[1], second[1]), (False, False))
        self.assertEqual(first[0]["fingerprint"], second[0]["fingerprint"])
        self.assertEqual(self.sites(), [A, B])

    def test_same_site_twice_counts(self):
        self.add(A)
        entry, dedup = self.add(A + "/other?x=1")
        self.assertEqual((dedup, entry["occurrence_count"], len(self.entries())), (True, 2, 1))

    def test_old_entry_takes_the_first_site_and_the_next_site_is_new(self):
        self.add()
        self.forget_sites()
        entry, dedup = self.add(A)
        self.assertEqual((dedup, entry["id"], entry["site"]), (True, "OBS-001", A))
        self.assertFalse(self.add(B)[1])
        self.assertEqual(self.sites(), [A, B])

    def test_the_exact_site_wins_over_an_unknown_one(self):
        self.add(A, ts="2026-12-01T00:00:00+00:00")
        self.add(B, ts="2026-12-02T00:00:00+00:00")
        cat = store.load_catalog(self.ws)
        cat["observations"][1]["site"] = ""
        store.save_catalog(self.ws, cat)
        self.assertEqual(self.add(A)[0]["id"], "OBS-001")

    def test_record_without_site_counts_on_the_most_recent(self):
        self.add(A, ts="2026-12-03T00:00:00+00:00")
        self.add(B, ts="2026-12-02T00:00:00+00:00")
        entry, dedup = self.add(ts="2026-12-04T00:00:00+00:00")
        self.assertEqual((dedup, entry["site"], entry["occurrence_count"]), (True, A, 2))

    def test_opaque_site_is_accepted_without_one(self):
        for raw in ("null", "file:///x", 7):
            with self.subTest(raw=raw):
                self.assertEqual(self.add(raw, message=f"from {raw}")[0]["site"], "")

    def test_credentials_reach_neither_the_catalog_nor_the_raw_log(self):
        self.add("https://user:secret@a.example.test/x?token=1")
        for name in (store.CATALOG_NAME, store.RAW_NAME):
            text = (self.ws / ".diagnostics" / name).read_text(encoding="utf-8")
            self.assertIn(A, text)
            self.assertNotIn("secret", text)
            self.assertNotIn("token", text)

    def test_resolved_entry_of_another_site_stays_resolved(self):
        first = self.add(A)[0]
        store.update_status(self.ws, first["id"], "resolved", resolution="fixed")
        second, dedup = self.add(B)
        self.assertFalse(dedup)
        self.assertEqual({e["id"]: e["status"] for e in self.entries()}, {first["id"]: "resolved", second["id"]: "open"})

    def test_wording_key_does_not_depend_on_the_site(self):
        self.assertEqual(self.add(A)[0]["wording_key"], self.add(B)[0]["wording_key"])


class TestSharedFingerprint(SiteBase):
    def setUp(self):
        super().setUp()
        self.fp = self.add(A)[0]["fingerprint"]
        self.add(B)

    def cli(self, *argv):
        parser = argparse.ArgumentParser()
        cli.register_parser(parser.add_subparsers(dest="command"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.cmd_observations(parser.parse_args(["observations", *argv, "--path", str(self.ws)]))
        return code, out.getvalue()

    def test_store_refuses_and_names_both(self):
        for call in (
            lambda: store.get_observation(self.ws, self.fp),
            lambda: store.update_status(self.ws, self.fp, "triaged"),
            lambda: store.patch_observation(self.ws, self.fp, {"message": "x"}),
            lambda: store.delete_observation(self.ws, self.fp),
        ):
            with self.assertRaisesRegex(ValueError, "OBS-001, OBS-002"):
                call()
        self.assertEqual(self.sites(), [A, B])
        self.assertEqual(store.get_observation(self.ws, "obs-002")["site"], B)

    def test_every_cli_lookup_refuses(self):
        for argv in (("show",), ("dismiss", "--reason", "r"), ("capture",)):
            with self.subTest(action=argv[0]):
                code, out = self.cli(*argv, "--id", self.fp)
                self.assertEqual(code, 2)
                self.assertIn("OBS-001, OBS-002", out)

    def test_show_still_prints_the_other_ids_and_the_site(self):
        code, out = self.cli("show", self.fp, "OBS-002")
        self.assertEqual(code, 2)
        self.assertIn(f"site: {B}", out)

    def test_every_route_refuses(self):
        one = f"/observations/{self.fp}"
        for method, path, payload in (
            ("GET", one, None), ("DELETE", one, None), ("PATCH", one, {"message": "x"}),
            ("POST", one + "/screenshot", {"tier": 5, "capture_failed": "x"}), ("GET", one + "/screenshot/1", None),
            ("DELETE", one + "/screenshot/1", None), ("POST", "/capture-requests", {"obs_id": self.fp, "full": True}),
        ):
            with self.subTest(route=f"{method} {path}"):
                status, body = self.call(method, path, payload=payload)
                self.assertEqual((status, body["error"]), (400, "invalid_record"))
                self.assertIn("OBS-001, OBS-002", body["message"])


class TestRoutes(SiteBase):
    def test_dry_run_and_list_know_the_site(self):
        self.add(A)
        record = {"kind": "note", "message": "same note", "page_path": "/courses"}
        for where, known in ((A, True), (B, False), (None, True)):
            _, body = self.call("POST", "/observation", "dry_run=1", {**record, "site": where})
            self.assertEqual(body["deduplicated"], known, where)
        self.assertEqual(self.call("GET", "/observations")[1]["observations"][0]["site"], A)

    def test_export_leaves_the_site_out_unless_asked(self):
        self.add(A, attrs={"site": "an attribute"}, selector="#x")
        plain = self.call("GET", "/observations/export")[1]["observations"][0]
        self.assertNotIn("site", plain)
        self.assertNotIn("a.example.test", json.dumps(plain))
        self.assertEqual(plain["attrs"], {"site": "an attribute"})
        self.assertEqual(self.call("GET", "/observations/export", "site=1")[1]["observations"][0]["site"], A)


class TestImport(SiteBase):
    def fill(self):
        self.add(A)
        self.add(B)

    def test_export_with_sites_keeps_them_apart(self):
        self.fill()
        target = self.new_ws()
        self.add(B, ws=target)
        res = store.import_observations(target, store.export_observations(self.ws, include_site=True))
        self.assertEqual((res["imported"], self.sites(target)), (1, [A, B]))

    def test_default_export_keeps_both_and_imports_again_without_changes(self):
        self.fill()
        bundle = store.export_observations(self.ws)
        target = self.new_ws()
        self.assertEqual(store.import_observations(target, bundle)["imported"], 2)
        for ws in (target, self.ws):
            res = store.import_observations(ws, bundle)
            self.assertEqual((res["imported"], res["skipped"]), (0, 2))
        self.assertEqual(self.sites(), [A, B])

    def test_same_uid_wins_over_the_site_and_the_local_site_stays(self):
        self.add(A)
        bundle = store.export_observations(self.ws, include_site=True)
        bundle["observations"][0]["site"] = B
        self.assertEqual(store.import_observations(self.ws, bundle)["imported"], 0)
        self.assertEqual(self.sites(), [A])

    def test_entry_without_site_takes_it_from_the_bundle(self):
        self.add(A)
        bundle = store.export_observations(self.ws, include_site=True)
        self.forget_sites()
        store.import_observations(self.ws, bundle)
        self.assertEqual(self.sites(), [A])

    def test_same_id_and_first_seen_do_not_join_two_sites(self):
        self.add(A)
        bundle = store.export_observations(self.ws, include_site=True)
        bundle["observations"][0].update(site=B, message="another text")
        bundle["observations"][0].pop("uid")
        self.assertEqual(store.import_observations(self.ws, bundle)["imported"], 1)

    def test_a_record_without_site_does_not_take_the_entry_of_a_known_one(self):
        self.add(A)
        target = self.new_ws()
        self.add(A, ws=target)
        known = store.export_observations(self.ws, include_site=True)["observations"][0]
        unknown = {**known, "id": "OBS-009", "uid": "f" * 32, "site": ""}
        store.import_observations(target, {"observations": [unknown, known]})
        self.assertEqual(self.sites(target), ["", A])


class TestPull(SiteBase):
    def pull(self, source, target):
        with stub.StubServer(source) as srv:
            return pull.pull(target, srv.url)

    def test_sites_are_kept_apart_and_a_second_pull_changes_nothing(self):
        self.add(A)
        self.add(B)
        target = self.new_ws()
        self.add(B, ws=target)
        self.assertEqual(self.pull(self.ws, target)["new"], 1)
        self.assertEqual(self.sites(target), [A, B])
        again = self.pull(self.ws, target)
        self.assertEqual((again["new"], again["updated"]), (0, 0))

    def test_local_entry_without_site_takes_it_even_when_nothing_else_changed(self):
        self.add(A)
        target = self.new_ws()
        self.pull(self.ws, target)
        self.forget_sites(target)
        self.assertEqual(self.pull(self.ws, target)["unchanged"], 1)
        self.assertEqual(self.sites(target), [A])

    def test_source_that_does_not_know_sites_matches_as_before(self):
        self.add()
        self.forget_sites()
        target = self.new_ws()
        self.add(A, ws=target)
        self.assertEqual(self.pull(self.ws, target)["new"], 0)
        self.assertEqual(self.sites(target), [A])


if __name__ == "__main__":
    unittest.main()
