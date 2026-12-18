#!/usr/bin/env python3
"""Permanent observation identity (OBS-019): import, pull and ID rules, through the public store functions."""

import copy
import shutil
import tempfile
import unittest
from pathlib import Path

import _obs_stub as stub
import observation_pull as pull
import observation_store as store


def legacy(ws):
    """Rewrite a store the way catalogs looked before uids existed."""
    cat = store.load_catalog(ws)
    cat.pop("highest_id", None)
    for e in cat["observations"]:
        e.pop("uid", None)
    store.save_catalog(ws, cat)
    cat = store.load_catalog(ws)
    cat.pop("highest_id", None)
    (ws / ".diagnostics" / store.CATALOG_NAME).write_text(store.json.dumps(cat), encoding="utf-8")


class IdentityBase(unittest.TestCase):
    def setUp(self):
        self.a = self._ws()
        self.b = self._ws()

    def _ws(self):
        ws = Path(tempfile.mkdtemp(prefix="obs_ident_")).resolve()
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        return ws

    def add(self, ws, message, **kw):
        return store.add_observation(ws, {"kind": "note", "message": message, **kw})[0]

    def messages(self, ws):
        return {e["id"]: e["message"] for e in store.load_catalog(ws)["observations"]}

    def links(self, ws, message):
        return next(e["related_ids"] for e in store.load_catalog(ws)["observations"] if e["message"] == message)

    def counts(self, res):
        return res["imported"], res["updated"], res["skipped"]


class TestImport(IdentityBase):
    def test_two_machines_with_the_same_ids_lose_nothing(self):
        for ws, name in ((self.a, "a"), (self.b, "b")):
            self.add(ws, f"{name} one")
            self.add(ws, f"{name} two")
        for make_legacy in (False, True):
            with self.subTest(legacy=make_legacy):
                target = self._ws()
                store.import_observations(target, store.export_observations(self.a))
                if make_legacy:
                    legacy(target)
                    legacy(self.b)
                res = store.import_observations(target, store.export_observations(self.b))
                self.assertEqual(self.counts(res), (2, 0, 0))
                self.assertEqual(sorted(self.messages(target).values()), ["a one", "a two", "b one", "b two"])
                self.assertEqual(len(self.messages(target)), 4)

    def test_own_export_unchanged_is_skipped(self):
        one = self.add(self.a, "one")
        self.add(self.a, "two", related_ids=[one["id"]])
        res = store.import_observations(self.a, store.export_observations(self.a))
        self.assertEqual((self.counts(res), res["dropped_links"]), ((0, 0, 2), []))

    def test_message_edited_on_either_side_updates(self):
        for use_legacy in (False, True):
            for side in ("bundle", "store"):
                with self.subTest(legacy=use_legacy, side=side):
                    ws = self._ws()
                    entry = self.add(ws, "before")
                    if use_legacy:
                        legacy(ws)
                    bundle = store.export_observations(ws)
                    if side == "bundle":
                        bundle["observations"][0]["message"] = "after"
                    else:
                        store.patch_observation(ws, entry["id"], {"message": "after"})
                    res = store.import_observations(ws, bundle)
                    self.assertEqual(self.counts(res), (0, 1, 0))
                    self.assertEqual(self.messages(ws), {"OBS-001": "after" if side == "bundle" else "before"})

    def test_different_uids_never_match_through_id_and_first_seen(self):
        ts = "2026-11-01T00:00:00+00:00"
        self.add(self.a, "mine", ts=ts)
        self.add(self.b, "theirs", ts=ts)
        res = store.import_observations(self.a, store.export_observations(self.b))
        self.assertEqual(self.counts(res), (1, 0, 0))

    def test_same_finding_on_two_machines_merges(self):
        mine = self.add(self.a, "same finding")
        theirs = self.add(self.b, "same finding")
        self.assertNotEqual(mine["uid"], theirs["uid"])
        res = store.import_observations(self.a, store.export_observations(self.b))
        self.assertEqual((res["imported"], res["total"]), (0, 1))
        self.assertEqual(store.get_observation(self.a, "OBS-001")["uid"], mine["uid"])

    def test_uid_match_wins_over_another_entry_with_the_same_fingerprint(self):
        self.add(self.a, "first")
        self.add(self.a, "second")
        bundle = store.export_observations(self.a)
        item = next(o for o in bundle["observations"] if o["id"] == "OBS-002")
        item["message"] = "first"
        bundle["observations"].sort(key=lambda o: o["id"], reverse=True)
        store.import_observations(self.a, bundle)
        self.assertEqual(self.messages(self.a), {"OBS-001": "first", "OBS-002": "first"})

    def test_old_record_adopts_the_uid_even_when_skipped(self):
        self.add(self.a, "x")
        bundle = store.export_observations(self.a)
        legacy(self.a)
        res = store.import_observations(self.a, bundle)
        self.assertEqual(self.counts(res), (0, 0, 1))
        self.assertEqual(store.get_observation(self.a, "OBS-001")["uid"], bundle["observations"][0]["uid"])

    def test_malformed_uid_is_replaced(self):
        self.add(self.b, "x")
        for bad in ("", "a b", "z" * 200, 7, None, {"x": 1}):
            bundle = store.export_observations(self.b)
            bundle["observations"][0]["uid"] = bad
            target = self._ws()
            store.import_observations(target, bundle)
            uid = store.get_observation(target, "OBS-001")["uid"]
            self.assertRegex(uid, r"^[0-9a-f]{32}$")


class TestImportLinks(IdentityBase):
    def test_link_follows_the_renumbered_target(self):
        for i in range(12):
            self.add(self.a, f"local {i}")
        self.add(self.b, "source")
        self.add(self.b, "target")
        store.patch_observation(self.b, "OBS-001", {"related_ids": ["OBS-002"]})
        res = store.import_observations(self.a, store.export_observations(self.b))
        new_id = next(k for k, v in self.messages(self.a).items() if v == "target")
        self.assertNotEqual(new_id, "OBS-002")
        self.assertEqual((self.links(self.a, "source"), res["dropped_links"]), ([new_id], []))

    def test_link_outside_the_bundle_is_dropped_and_reported(self):
        self.add(self.a, "local one")
        self.add(self.a, "local two")
        self.add(self.b, "source", related_ids=["OBS-002"])
        res = store.import_observations(self.a, store.export_observations(self.b))
        self.assertEqual(self.links(self.a, "source"), [])
        self.assertEqual(res["dropped_links"], [{"id": "OBS-003", "link": "OBS-002"}])

    def test_partial_export_of_this_store_keeps_its_links(self):
        self.add(self.a, "source", related_ids=["OBS-002"])
        self.add(self.a, "done")
        store.update_status(self.a, "OBS-002", "resolved")
        res = store.import_observations(self.a, store.export_observations(self.a, status="active"))
        self.assertEqual((self.counts(res), res["dropped_links"]), ((0, 0, 1), []))
        self.assertEqual(self.links(self.a, "source"), ["OBS-002"])

    def test_ambiguous_source_id_is_dropped_not_guessed(self):
        self.add(self.b, "source", related_ids=["OBS-002"])
        bundle = store.export_observations(self.b)
        for day, msg in enumerate(("x", "y"), 1):
            item = copy.deepcopy(bundle["observations"][0])
            item.update(id="OBS-002", message=msg, uid="", related_ids=[], first_seen=f"2026-11-0{day}")
            bundle["observations"].append(item)
        res = store.import_observations(self.a, bundle)
        self.assertEqual(self.links(self.a, "source"), [])
        self.assertEqual([d["link"] for d in res["dropped_links"]], ["OBS-002"])


class TestIds(IdentityBase):
    def test_deleted_newest_id_is_not_reused(self):
        for use_legacy in (False, True):
            with self.subTest(legacy=use_legacy):
                ws = self._ws()
                self.add(ws, "one")
                self.add(ws, "two")
                if use_legacy:
                    legacy(ws)
                store.delete_observation(ws, "OBS-002")
                self.assertEqual(self.add(ws, "three")["id"], "OBS-003")

    def test_import_and_pull_do_not_reuse_a_deleted_id(self):
        self.add(self.a, "one")
        store.delete_observation(self.a, "OBS-001")
        self.add(self.b, "theirs")
        store.import_observations(self.a, store.export_observations(self.b))
        self.assertEqual(list(self.messages(self.a)), ["OBS-002"])
        store.delete_observation(self.a, "OBS-002")
        with stub.StubServer(self.b) as srv:
            pull.pull(self.a, srv.url)
        self.assertEqual(list(self.messages(self.a)), ["OBS-003"])

    def test_clients_cannot_choose_or_change_the_uid(self):
        entry = self.add(self.a, "x", uid="f" * 32)
        self.assertNotEqual(entry["uid"], "f" * 32)
        after = store.patch_observation(self.a, entry["id"], {"uid": "e" * 32, "message": "y"})
        self.assertEqual(after["uid"], entry["uid"])


class TestPull(IdentityBase):
    def pull(self, **kw):
        with stub.StubServer(self.b) as srv:
            return pull.pull(self.a, srv.url, **kw)

    def outcome(self, res):
        return res["new"], res["updated"], res["unchanged"]

    def test_same_ids_different_content_lose_nothing_and_keep_the_uid(self):
        self.add(self.a, "mine")
        theirs = self.add(self.b, "theirs")
        self.assertEqual(self.outcome(self.pull()), (1, 0, 0))
        self.assertEqual(self.messages(self.a), {"OBS-001": "mine", "OBS-002": "theirs"})
        self.assertEqual(store.get_observation(self.a, "OBS-002")["uid"], theirs["uid"])

    def test_remote_edit_updates_in_place_then_is_unchanged(self):
        self.add(self.a, "mine")
        self.add(self.b, "before", ts="2026-11-01T00:00:00+00:00")
        self.pull()
        store.patch_observation(self.b, "OBS-001", {"message": "after"})
        self.assertEqual(self.outcome(self.pull()), (0, 1, 0))
        self.assertEqual(self.messages(self.a), {"OBS-001": "mine", "OBS-002": "after"})
        self.assertEqual(self.outcome(self.pull()), (0, 0, 1))

    def test_local_edit_survives_a_pull(self):
        self.add(self.b, "before", ts="2026-11-01T00:00:00+00:00")
        self.pull()
        store.patch_observation(self.a, "OBS-001", {"message": "local wording"})
        self.assertEqual(self.outcome(self.pull()), (0, 0, 1))
        self.assertEqual(self.messages(self.a), {"OBS-001": "local wording"})

    def test_links_are_remapped_or_dropped_and_reported(self):
        self.add(self.a, "mine")
        self.add(self.b, "source", related_ids=["OBS-002", "OBS-003"])
        self.add(self.b, "target")
        self.add(self.b, "done")
        store.update_status(self.b, "OBS-003", "resolved")
        res = self.pull(status="active")
        target = next(k for k, v in self.messages(self.a).items() if v == "target")
        self.assertEqual(self.links(self.a, "source"), [target])
        self.assertEqual([d["link"] for d in res["dropped_links"]], ["OBS-003"])

    def test_link_to_an_item_that_was_already_here(self):
        self.add(self.a, "mine")
        self.add(self.b, "target")
        self.pull()
        self.add(self.b, "source", related_ids=["OBS-001"])
        self.assertEqual(self.outcome(self.pull()), (1, 0, 1))
        self.assertEqual(self.links(self.a, "source"), ["OBS-002"])

    def test_old_local_record_adopts_the_listed_uid(self):
        theirs = self.add(self.b, "theirs")
        self.pull()
        legacy(self.a)
        self.assertEqual(self.outcome(self.pull()), (0, 0, 1))
        self.assertEqual(store.get_observation(self.a, "OBS-001")["uid"], theirs["uid"])


if __name__ == "__main__":
    unittest.main()
