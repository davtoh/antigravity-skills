#!/usr/bin/env python3
"""Pull and import never lose wording or link to the wrong observation (review of OBS-019)."""

import unittest

import _obs_stub as stub
import observation_merge as merge
import observation_pull as pull
import observation_store as store
from test_observation_identity import IdentityBase, legacy

TS = "2026-11-01T00:00:00+00:00"


class PullBase(IdentityBase):
    def pull(self, target=None, source=None):
        with stub.StubServer(source or self.b) as srv:
            return pull.pull(target or self.a, srv.url)

    def outcome(self, res):
        return res["new"], res["updated"], res["unchanged"]


class TestEditDirection(PullBase):
    def test_local_wording_survives_a_remote_change_that_is_not_an_edit(self):
        changes = ({"status": "dismissed"}, {"related_ids": ["OBS-009"]},
                   {"add_trace": {"recording_id": "r1", "timeline": []}})
        for change in changes:
            with self.subTest(change=change):
                a, b = self._ws(), self._ws()
                self.add(b, "orig", ts=TS)
                self.pull(a, b)
                store.patch_observation(a, "OBS-001", {"message": "local wording"})
                store.patch_observation(b, "OBS-001", change)
                res = self.pull(a, b)
                self.assertEqual(self.messages(a), {"OBS-001": "local wording"})
                self.assertEqual(res["conflicts"], [])

    def test_edited_on_both_sides_keeps_local_and_reports_it(self):
        self.add(self.b, "orig", ts=TS)
        self.pull()
        store.patch_observation(self.a, "OBS-001", {"message": "local wording"})
        store.patch_observation(self.b, "OBS-001", {"message": "remote wording"})
        for _ in range(2):
            res = self.pull()
            self.assertEqual(self.messages(self.a), {"OBS-001": "local wording"})
            self.assertEqual([(c["id"], c["source_id"]) for c in res["conflicts"]], [("OBS-001", "OBS-001")])

    def test_remote_edit_is_taken_after_a_local_status_change(self):
        self.add(self.b, "orig", ts=TS)
        self.pull()
        store.patch_observation(self.a, "OBS-001", {"status": "triaged"})
        store.patch_observation(self.b, "OBS-001", {"message": "remote wording"})
        self.assertEqual(self.outcome(self.pull()), (0, 1, 0))
        self.assertEqual(self.messages(self.a), {"OBS-001": "remote wording"})
        self.assertEqual(store.get_observation(self.a, "OBS-001")["status"], "triaged")

    def test_edit_made_between_export_and_import_is_pulled(self):
        self.add(self.b, "orig")
        bundle = store.export_observations(self.b)
        store.patch_observation(self.b, "OBS-001", {"message": "edited"})
        store.import_observations(self.a, bundle)
        self.assertEqual(self.outcome(self.pull()), (0, 1, 0))
        self.assertEqual(self.messages(self.a), {"OBS-001": "edited"})

    def test_a_stale_copy_elsewhere_does_not_bring_old_wording_back(self):
        c = self._ws()
        self.add(self.b, "orig", ts=TS)
        self.pull()
        self.pull(c)
        store.patch_observation(self.b, "OBS-001", {"message": "edited"})
        self.pull()
        store.patch_observation(c, "OBS-001", {"status": "triaged"})
        self.pull(source=c)
        self.assertEqual(self.messages(self.a), {"OBS-001": "edited"})

    def test_copy_pulled_before_this_bookkeeping_existed(self):
        for edited in (False, True):
            with self.subTest(local_edit=edited):
                a, b = self._ws(), self._ws()
                self.add(b, "orig", ts=TS)
                self.pull(a, b)
                if edited:
                    store.patch_observation(a, "OBS-001", {"message": "local wording"})
                cat = store.load_catalog(a)
                cat["observations"][0].pop("revisions")
                store.save_catalog(a, cat)
                store.patch_observation(b, "OBS-001", {"message": "remote wording"})
                res = self.pull(a, b)
                self.assertEqual(self.messages(a), {"OBS-001": "local wording" if edited else "remote wording"})
                self.assertEqual(len(res["conflicts"]), int(edited))

    def test_a_remote_edit_without_updated_at_is_taken(self):
        cat = store.load_catalog(self.a)
        row = {"id": "OBS-001", "uid": "u" * 32, "kind": "note", "message": "one", "fingerprint": "f1", "last_seen": TS,
               "revisions": ["r" + "1" * 16]}
        merge.merge_remote(cat, row, "u")
        self.assertEqual(merge.merge_remote(cat, {**row, "message": "two", "fingerprint": "f2",
                                                  "revisions": ["r" + "1" * 16, "r" + "2" * 16]}, "u"), "updated")
        self.assertEqual(cat["observations"][0]["message"], "two")


class TestEditsBetweenSeveralStores(PullBase):
    def edit(self, ws, message):
        store.patch_observation(ws, "OBS-001", {"message": message})

    def test_the_store_that_logged_it_is_not_reverted_by_a_stale_copy(self):
        for how in ("pull", "import"):
            with self.subTest(how=how):
                a, b, c = self._ws(), self._ws(), self._ws()
                self.add(a, "v1", ts=TS)
                self.pull(b, a)
                self.pull(c, a)
                self.edit(b, "v2")
                if how == "pull":
                    self.pull(a, b)
                else:
                    store.import_observations(a, store.export_observations(b))
                for source in (c, b):
                    self.assertEqual(self.outcome(self.pull(a, source)), (0, 0, 1))
                    self.assertEqual(self.messages(a), {"OBS-001": "v2"})

    def test_no_conflict_when_only_one_side_edited(self):
        self.add(self.a, "v1", ts=TS)
        self.pull(self.b, self.a)
        self.edit(self.a, "v2")
        res = self.pull()
        self.assertEqual((self.messages(self.a), res["conflicts"]), ({"OBS-001": "v2"}, []))
        self.pull(self.b, self.a)
        self.edit(self.b, "v3")
        store.patch_observation(self.a, "OBS-001", {"status": "triaged"})
        res = self.pull()
        self.assertEqual((self.messages(self.a), res["conflicts"]), ({"OBS-001": "v3"}, []))

    def test_a_reverted_edit_is_pulled(self):
        self.add(self.b, "v1", ts=TS)
        self.pull()
        for text in ("v2", "v1"):
            self.edit(self.b, text)
            self.assertEqual(self.outcome(self.pull()), (0, 1, 0))
            self.assertEqual(self.messages(self.a), {"OBS-001": text})

    def test_two_sources_that_both_edited_are_a_conflict(self):
        c, origin = self._ws(), self._ws()
        self.add(origin, "v1", ts=TS)
        for ws in (self.a, self.b, c):
            self.pull(ws, origin)
        self.edit(self.b, "from b")
        self.edit(c, "from c")
        self.pull()
        self.assertEqual(len(self.pull(source=c)["conflicts"]), 1)
        self.assertEqual(self.messages(self.a), {"OBS-001": "from b"})

    def test_edits_the_fingerprint_cannot_see(self):
        self.add(self.b, "timeout 10000 ms", ts=TS)
        self.pull()
        self.edit(self.b, "timeout 20000 ms")
        self.assertEqual(self.outcome(self.pull()), (0, 1, 0))
        self.edit(self.a, "timeout 25000 ms")
        self.edit(self.b, "request timeout 20000 ms")
        self.assertEqual(len(self.pull()["conflicts"]), 1)
        self.assertEqual(self.messages(self.a), {"OBS-001": "timeout 25000 ms"})

    def test_elements_attached_here_survive_an_edit_at_the_source(self):
        store.add_observation(self.b, {"kind": "element", "message": "v1", "selector": "#one", "ts": TS})
        self.pull()
        store.patch_observation(self.a, "OBS-001", {"elements": [{"selector": "#one"}, {"selector": "#two"}]})
        self.edit(self.b, "v2")
        self.assertEqual(len(self.pull()["conflicts"]), 1)
        self.assertEqual(len(store.get_observation(self.a, "OBS-001")["elements"]), 2)

    def test_network_status_change_is_not_an_edit(self):
        store.add_observation(self.b, {"kind": "network", "message": "500", "url_path": "/x", "ts": TS})
        self.pull()
        self.edit(self.a, "local")
        store.patch_observation(self.b, "OBS-001", {"status": "triaged"})
        res = self.pull()
        self.assertEqual((self.messages(self.a), res["conflicts"]), ({"OBS-001": "local"}, []))

    def test_conflict_ends_when_both_say_the_same(self):
        self.add(self.b, "v1", ts=TS)
        self.pull()
        self.edit(self.a, "mine")
        self.edit(self.b, "theirs")
        self.assertEqual(len(self.pull()["conflicts"]), 1)
        self.edit(self.a, "theirs")
        self.assertEqual(self.pull()["conflicts"], [])
        self.edit(self.b, "later")
        self.assertEqual(self.outcome(self.pull()), (0, 1, 0))

    def test_importing_an_older_export_is_a_new_edit(self):
        self.add(self.a, "v1", ts=TS)
        bundle = store.export_observations(self.a)
        self.edit(self.a, "v2")
        self.pull(self.b, self.a)
        store.import_observations(self.a, bundle)
        self.assertEqual(self.outcome(self.pull(self.b, self.a)), (0, 1, 0))
        self.assertEqual(self.messages(self.b), {"OBS-001": "v1"})

    def test_malformed_revisions_from_a_source_are_ignored(self):
        self.add(self.b, "v1", ts=TS)
        for bad in ("x", [1, None, "r1"], {"a": 1}, []):
            bundle = store.export_observations(self.b)
            bundle["observations"][0]["revisions"] = bad
            target = self._ws()
            store.import_observations(target, bundle)
            self.assertRegex(store.get_observation(target, "OBS-001")["revisions"][0], r"^c[0-9a-f]{16}$")


class TestOneToOneMatching(PullBase):
    def test_old_records_sharing_first_seen_are_not_merged(self):
        for how in ("import", "pull"):
            for use_legacy in (False, True):
                with self.subTest(how=how, legacy=use_legacy):
                    a, b = self._ws(), self._ws()
                    self.add(b, "first bug", ts=TS)
                    self.add(b, "second bug", ts=TS)
                    if use_legacy:
                        legacy(b)
                    if how == "pull":
                        self.pull(a, b)
                    else:
                        store.import_observations(a, store.export_observations(b))
                    self.assertEqual(sorted(self.messages(a).values()), ["first bug", "second bug"])

    def test_old_records_sharing_first_seen_stay_apart_on_a_later_run(self):
        for how in ("import", "pull"):
            with self.subTest(how=how):
                a, b = self._ws(), self._ws()
                self.add(b, "first", ts=TS)
                self.add(b, "second", ts=TS)
                legacy(b)
                for active_only in (False, True):
                    if active_only:
                        store.update_status(b, "OBS-002", "resolved")
                        store.patch_observation(b, "OBS-001", {"message": "first edited"})
                        legacy(b)
                    if how == "pull":
                        with stub.StubServer(b) as srv:
                            pull.pull(a, srv.url, status="active" if active_only else "all")
                    else:
                        store.import_observations(a, store.export_observations(b, status="active" if active_only else "all"))
                self.assertEqual(sorted(self.messages(a).values()), ["first edited", "second"])

    def test_new_finding_that_reuses_an_edited_wording(self):
        self.add(self.b, "orig")
        self.pull()
        store.patch_observation(self.b, "OBS-001", {"message": "edited"})
        self.add(self.b, "orig")
        self.add(self.b, "linker", related_ids=["OBS-002"])
        self.assertEqual(self.outcome(self.pull()), (2, 1, 0))
        self.assertEqual(sorted(self.messages(self.a).values()), ["edited", "linker", "orig"])
        target = next(k for k, v in self.messages(self.a).items() if v == "orig")
        self.assertEqual(self.links(self.a, "linker"), [target])
        self.assertEqual(self.outcome(self.pull()), (0, 0, 3))

    def test_dropped_link_is_reported_when_the_ids_only_look_alike(self):
        for ws, name in ((self.a, "a"), (self.b, "b")):
            self.add(ws, "same finding", related_ids=["OBS-002"])
            self.add(ws, f"{name} other")
        store.update_status(self.b, "OBS-002", "resolved")
        res = store.import_observations(self.a, store.export_observations(self.b, status="active"))
        self.assertEqual(res["dropped_links"], [{"id": "OBS-001", "link": "OBS-002"}])
        self.assertEqual(self.links(self.a, "same finding"), ["OBS-002"])


if __name__ == "__main__":
    unittest.main()
