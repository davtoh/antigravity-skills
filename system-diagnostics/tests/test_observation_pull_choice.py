#!/usr/bin/env python3
"""Pull changes wording only when the history proves the source is newer; otherwise a person chooses (OBS-019)."""

import random
import unittest

import _obs_stub as stub
import observation_pull as pull
import observation_store as store
from test_observation_identity import IdentityBase

TS = "2026-11-01T00:00:00+00:00"
NEW_FIELDS = ("uid", "revisions", "same_wording", "origin_id")


class ChoiceBase(IdentityBase):
    def pull(self, target=None, source=None, **kw):
        with stub.StubServer(source or self.b) as srv:
            return pull.pull(target or self.a, srv.url, **kw)

    def edit(self, ws, message, oid="OBS-001"):
        store.patch_observation(ws, oid, {"message": message})

    def strip(self, ws, *fields):
        """Make a catalog look as an older version wrote it."""
        cat = store.load_catalog(ws)
        for entry in cat["observations"]:
            for field in fields or NEW_FIELDS:
                entry.pop(field, None)
        store.save_catalog(ws, cat)

    def element(self, ws, message, *selectors):
        return store.add_observation(ws, {"kind": "element", "message": message, "ts": TS,
                                          "elements": [{"selector": s} for s in selectors]})[0]

    def selectors(self, ws, oid="OBS-001"):
        return [e["selector"] for e in store.get_observation(ws, oid)["elements"]]

    def both_edited(self):
        self.add(self.b, "orig", ts=TS)
        self.pull()
        self.edit(self.a, "mine")
        self.edit(self.b, "theirs")
        return self.pull()["conflicts"][0]

    def choose(self, conflict, choice, **kw):
        return self.pull(choices={conflict["id"]: (choice, conflict["version"])}, **kw)


class TestNothingIsGuessed(ChoiceBase):
    def asked(self, res):
        return len(res["conflicts"])

    def test_number_edit_survives_when_the_finding_was_logged_separately(self):
        self.add(self.a, "timeout 10000 ms", ts=TS)
        self.strip(self.a)
        self.edit(self.a, "timeout 25000 ms")
        self.add(self.b, "timeout 10000 ms")
        self.pull()
        self.edit(self.b, "request timeout")
        self.pull()
        self.assertIn("timeout 25000 ms", self.messages(self.a).values())

    def test_elements_survive_a_source_without_revisions(self):
        self.element(self.a, "broken", "#one")
        self.pull(self.b, self.a)
        self.strip(self.b, "revisions", "same_wording")
        store.patch_observation(self.a, "OBS-001", {"elements": [{"selector": "#one"}, {"selector": "#two"}]})
        self.pull()
        self.edit(self.b, "broken on save")
        self.strip(self.b, "revisions", "same_wording")
        self.assertEqual(self.asked(self.pull()), 1)
        self.assertEqual(self.selectors(self.a), ["#one", "#two"])

    def test_elements_of_an_upgraded_store_survive_in_both_directions(self):
        for mine, theirs in ((["#one", "#two"], ["#one"]), (["#one"], ["#one", "#two"])):
            with self.subTest(mine=mine):
                a, b = self._ws(), self._ws()
                self.element(a, "broken", *mine)
                self.strip(a)
                self.element(b, "broken", *theirs)
                self.pull(a, b)
                self.edit(a, "broken in a")
                self.pull(b, a)
                self.edit(b, "broken in b")
                self.pull(a, b)
                self.assertEqual((self.selectors(a), self.selectors(b)), (mine, theirs))

    def test_stale_copy_does_not_revert_a_store_that_imported_before_upgrading(self):
        c = self._ws()
        self.add(self.a, "v1", ts=TS)
        self.pull(self.b, self.a)
        self.pull(c, self.a)
        self.edit(self.b, "v2")
        store.import_observations(self.a, store.export_observations(self.b))
        self.strip(self.a, "revisions", "same_wording")
        self.pull(source=c)
        self.assertEqual(self.messages(self.a), {"OBS-001": "v2"})

    def test_two_sources_without_revisions_that_both_edited(self):
        c = self._ws()
        self.add(self.b, "v1", ts=TS)
        self.pull(c)
        self.pull()
        self.edit(self.b, "from b")
        self.edit(c, "from c")
        for ws in (self.b, c):
            self.strip(ws, "revisions", "same_wording")
        first = self.pull()
        if first["conflicts"]:
            self.choose(first["conflicts"][0], "theirs")
        self.assertEqual(self.asked(self.pull(source=c)), 1)
        self.assertEqual(self.messages(self.a), {"OBS-001": "from b"})

    def test_no_question_after_the_same_wording_was_joined(self):
        c = self._ws()
        self.add(self.a, "same", ts=TS)
        self.add(self.b, "same", ts=TS)
        self.pull(c, self.a)
        self.assertEqual(self.asked(self.pull()), 0)
        self.edit(c, "edited in c")
        self.assertEqual(self.asked(self.pull(c, self.a)), 0)
        self.assertEqual(self.asked(self.pull(self.a, c)), 0)
        self.assertEqual(self.messages(self.a), {"OBS-001": "edited in c"})

    def test_no_question_for_an_unedited_copy_without_revisions(self):
        self.add(self.a, "v1", ts=TS)
        self.pull(self.b, self.a)
        self.strip(self.b, "revisions", "same_wording")
        self.edit(self.a, "v2")
        self.assertEqual(self.asked(self.pull()), 0)
        self.assertEqual(self.messages(self.a), {"OBS-001": "v2"})

    def test_a_damaged_history_is_asked_about_not_ignored(self):
        self.add(self.b, "v1", ts=TS)
        self.pull()
        self.edit(self.b, "v2")
        cat = store.load_catalog(self.b)
        cat["observations"][0]["revisions"][-1] = "BAD"
        store.save_catalog(self.b, cat)
        self.assertEqual(self.asked(self.pull()), 1)


class TestEditsByAnOlderVersion(ChoiceBase):
    """An older copy of this code keeps `revisions` when it edits, but adds nothing to it."""

    def old_edit(self, ws, message, *selectors):
        cat = store.load_catalog(ws)
        entry = cat["observations"][0]
        entry["message"] = message
        entry["elements"] = [{"selector": s, "rect": None, "attrs": {}} for s in selectors]
        store.save_catalog(ws, cat)

    def setUp(self):
        super().setUp()
        self.element(self.b, "slow 10000 ms", "#one")
        self.pull()

    def test_it_is_not_replaced_silently(self):
        for later in ("", "triaged"):
            with self.subTest(status_changed_after=bool(later)):
                self.old_edit(self.a, "slow 25000 ms", "#one", "#two")
                if later:
                    store.patch_observation(self.a, "OBS-001", {"status": later})
                self.edit(self.b, f"slow on save {later}")
                self.assertEqual(len(self.pull()["conflicts"]), 1)
                self.assertEqual(self.selectors(self.a), ["#one", "#two"])

    def test_it_reaches_other_stores(self):
        for how in ("pull", "import"):
            self.old_edit(self.a, f"old edit, {how}", "#one")
            if how == "pull":
                self.assertEqual(self.pull(self.b, self.a)["updated"], 1)
            else:
                store.import_observations(self.b, store.export_observations(self.a))
            self.assertEqual(self.messages(self.b), {"OBS-001": f"old edit, {how}"})
            self.assertEqual(self.pull()["conflicts"], [])

    def test_a_later_edit_keeps_it_in_the_history(self):
        self.old_edit(self.a, "old edit", "#one")
        self.pull(self.b, self.a)
        self.edit(self.a, "new edit")
        res = self.pull(self.b, self.a)
        self.assertEqual((res["updated"], res["conflicts"]), (1, []))


class TestChoices(ChoiceBase):
    def settled(self):
        res = self.pull()
        self.assertEqual((res["new"], res["updated"], res["conflicts"]), (0, 0, []))

    def test_conflict_shows_both_sides(self):
        c = self.both_edited()
        self.assertEqual((c["ours"]["message"], c["theirs"]["message"]), ("mine", "theirs"))
        self.assertEqual((c["id"], c["source_id"]), ("OBS-001", "OBS-001"))
        self.assertRegex(c["version"], r"^[0-9a-f]{8}$")

    def test_ours_stays_travels_and_is_asked_again_only_after_a_new_edit(self):
        res = self.choose(self.both_edited(), "ours")
        self.assertEqual(res["resolved"], [{"id": "OBS-001", "choice": "ours"}])
        self.assertEqual(self.messages(self.a), {"OBS-001": "mine"})
        self.settled()
        self.edit(self.b, "theirs again")
        self.assertEqual(len(self.pull()["conflicts"]), 1)
        self.choose(self.pull()["conflicts"][0], "ours")
        self.assertEqual(self.pull(self.b, self.a)["conflicts"], [])
        self.assertEqual(self.messages(self.b), {"OBS-001": "mine"})

    def test_theirs_keeps_the_replaced_wording_in_history(self):
        self.element(self.b, "orig", "#one")
        self.pull()
        store.patch_observation(self.a, "OBS-001", {"message": "mine", "elements": [{"selector": "#one"}, {"selector": "#two"}]})
        self.edit(self.b, "theirs")
        self.choose(self.pull()["conflicts"][0], "theirs")
        entry = store.get_observation(self.a, "OBS-001")
        self.assertEqual((entry["message"], self.selectors(self.a)), ("theirs", ["#one"]))
        replaced = entry["history"][-1]["replaced"]
        self.assertEqual((replaced["message"], len(replaced["elements"])), ("mine", 2))
        self.settled()

    def test_both_adds_a_linked_observation(self):
        for with_uid in (True, False):
            with self.subTest(uid=with_uid):
                self.a, self.b = self._ws(), self._ws()
                self.add(self.a, "other")
                self.add(self.b, "orig", ts=TS)
                self.pull()
                self.edit(self.a, "mine", "OBS-002")
                self.edit(self.b, "theirs")
                if not with_uid:
                    self.strip(self.b, "uid")
                res = self.choose(self.pull()["conflicts"][0], "both")
                self.assertEqual(self.messages(self.a), {"OBS-001": "other", "OBS-002": "mine", "OBS-003": "theirs"})
                self.assertEqual((self.links(self.a, "mine"), self.links(self.a, "theirs")), (["OBS-003"], ["OBS-002"]))
                uids = [e["uid"] for e in store.load_catalog(self.a)["observations"]]
                self.assertEqual((len(set(uids)), res["dropped_links"]), (3, []))
                self.settled()

    def test_skip_writes_nothing_about_the_pair(self):
        self.both_edited()
        before = store.get_observation(self.a, "OBS-001")
        self.assertEqual(len(self.pull()["conflicts"]), 1)
        self.assertEqual(store.get_observation(self.a, "OBS-001"), before)

    def test_refused_when_not_in_conflict_or_changed_since(self):
        conflict = self.both_edited()
        cases = [{"OBS-001": ("ours", "00000000")}, {"OBS-001": ("ours", conflict["version"]), "OBS-777": ("ours", "x")}]
        for side in (None, self.b, self.a):
            if side:
                conflict = self.pull()["conflicts"][0]
                self.edit(side, f"changed {side.name}")
                cases = [{"OBS-001": ("theirs", conflict["version"])}]
            for choices in cases:
                with self.subTest(choices=choices):
                    self.add(self.b, f"new {random.random()}")
                    before = store.load_catalog(self.a)
                    with self.assertRaises(pull.PullError):
                        self.pull(choices=choices)
                    self.assertEqual(store.load_catalog(self.a), before)

    def test_one_answer_settles_one_wording_of_a_source_that_repeats_a_uid(self):
        self.both_edited()
        cat = store.load_catalog(self.b)
        twin = {**cat["observations"][0], "id": "OBS-002", "message": "second", "fingerprint": "OBS-NOTE-ffffff",
                "revisions": ["r" + "7" * 16], "same_wording": []}
        twin.pop("wording_key", None)
        cat["observations"].append(twin)
        store.save_catalog(self.b, cat)
        first = next(c for c in self.pull()["conflicts"] if c["theirs"]["message"] == "theirs")
        res = self.choose(first, "theirs")
        self.assertEqual(self.messages(self.a), {"OBS-001": "theirs"})
        self.assertEqual([c["theirs"]["message"] for c in res["conflicts"]], ["second"])

    def test_dry_run_writes_nothing(self):
        self.add(self.b, "new")
        self.assertEqual(self.pull(dry_run=True)["new"], 1)
        self.assertEqual(self.messages(self.a), {})


if __name__ == "__main__":
    unittest.main()
