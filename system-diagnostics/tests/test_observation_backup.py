#!/usr/bin/env python3
"""Backing up an observation store and restoring it (OBS-058)."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "scripts")]
import observation_attachments as attachments  # noqa: E402
import observation_backup as backup  # noqa: E402
import observation_projects as projects  # noqa: E402
import observation_screenshots as screenshots  # noqa: E402
import observation_store as store  # noqa: E402
import observation_token as token  # noqa: E402
from test_observation_projects import LOCAL, ProjectCase  # noqa: E402

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def tree(folder):
    """{relative path: bytes} of every file."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


class BackupCase(ProjectCase):
    """`self.ws` has two entries, one image, a project rule and a token."""

    def setUp(self):
        super().setUp()
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()
        self.out, self.diag = self.tmp / "saved", self.ws / ".diagnostics"
        self.a, self.b = self.add("first", LOCAL), self.add("second")
        self.shot = screenshots.attach(self.ws, self.a, {"png": PNG, "tier": 1})["path"]
        self.att = attachments.attach(self.ws, self.a, {"filename": "trace.log", "data": "bG9nIGxpbmUK"})["path"]
        projects.save_rules(self.ws, {LOCAL: "Shop"})
        self.secret = token.load_or_create(self.ws)

    def save(self):
        return backup.create(self.ws, self.out)

    def store_files(self, ws=None):
        found = tree((ws or self.ws) / ".diagnostics")
        return {name: data for name, data in found.items() if backup.allowed(name)}

    def kept(self):
        return sorted(self.diag.glob("replaced-*"))

    def edit_manifest(self, change):
        path = self.out / backup.MANIFEST
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8", newline="\n")


class Create(BackupCase):
    def test_copies_the_store_and_never_the_token(self):
        before = self.store_files()
        done = self.save()
        saved = tree(self.out)
        manifest = json.loads(saved.pop(backup.MANIFEST))
        self.assertEqual(saved, before)
        self.assertEqual({f["path"] for f in manifest["files"]}, set(saved))
        self.assertEqual((done["observations"], done["images"], done["attachments"], done["missing_images"]), (2, 1, 1, []))
        for name, data in tree(self.out).items():
            self.assertNotIn(self.secret.encode(), data, name)
            self.assertNotIn(token.TOKEN_NAME, name)

    def test_unknown_files_stay_out(self):
        (self.diag / "private.txt").write_text("x", encoding="utf-8")
        (self.diag / "screenshots" / "notes.txt").write_text("x", encoding="utf-8")
        self.save()
        self.assertFalse([n for n in tree(self.out) if n.endswith(".txt")])

    def test_refusals_write_nothing(self):
        self.out.mkdir()
        (self.out / "mine.txt").write_text("x", encoding="utf-8")
        for out in (self.out, self.out / "mine.txt", self.diag / "saved", self.diag, self.tmp / "no" / "parent"):
            with self.assertRaises((ValueError, OSError), msg=str(out)):
                backup.create(self.ws, out)
        self.assertEqual(list(tree(self.tmp)), ["saved/mine.txt"])
        self.assertFalse((self.diag / "saved").exists())

    def test_an_empty_folder_is_used(self):
        self.out.mkdir()
        self.save()
        self.assertTrue((self.out / backup.MANIFEST).is_file())

    def test_a_damaged_or_empty_store_is_not_backed_up(self):
        catalog = self.diag / store.CATALOG_NAME
        for text in ("{broken", "[]", '{"observations": []}'):
            catalog.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError, msg=text):
                self.save()
        catalog.unlink()
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(tree(self.tmp), {})

    def test_names_an_image_that_is_gone(self):
        (self.ws / self.shot).unlink()
        self.assertEqual(self.save()["missing_images"], [self.shot])


class Restore(BackupCase):
    def test_round_trip_after_the_store_is_deleted(self):
        before = self.store_files()
        self.save()
        shutil.rmtree(self.diag)
        backup.restore(self.ws, self.out)
        self.assertEqual(self.store_files(), before)
        self.assertEqual(self.kept(), [])
        self.assertEqual(self.ids(), [self.a, self.b])
        self.assertTrue(screenshots.read(self.ws, self.a, 1)["data"])
        self.assertTrue(attachments.read(self.ws, self.a, 1)["data"])

    def test_replacing_needs_a_yes_and_keeps_the_old_files(self):
        self.save()
        saved = self.store_files()
        newer = self.add("only here")
        screenshots.attach(self.ws, newer, {"png": PNG, "tier": 1})
        before = self.store_files()
        with self.assertRaisesRegex(ValueError, "--replace"):
            backup.restore(self.ws, self.out)
        self.assertEqual(self.store_files(), before)
        done = backup.restore(self.ws, self.out, replace=True)
        self.assertEqual(self.store_files(), saved)
        self.assertIn(f"attachments/{Path(self.att).name}", saved)
        self.assertEqual([Path(done["kept"])], self.kept())
        self.assertEqual(tree(self.kept()[0]), before)
        self.assertEqual(token.load_or_create(self.ws), self.secret)

    def test_a_damaged_store_counts_as_data(self):
        self.save()
        (self.diag / store.CATALOG_NAME).write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "--replace"):
            backup.restore(self.ws, self.out)
        backup.restore(self.ws, self.out, replace=True)
        self.assertEqual(self.ids(), [self.a, self.b])

    def test_preview_compares_and_writes_nothing(self):
        self.save()
        newer = self.add("only here")
        store.patch_observation(self.ws, self.a, {"message": "edited later"})
        before = tree(self.diag)
        seen = backup.preview(self.ws, self.out)
        self.assertEqual((seen["observations"], seen["images"], seen["current"]), (2, 1, 3))
        self.assertEqual((seen["only_here"], seen["different"], seen["needs_replace"]), ([newer], [self.a], True))
        self.assertEqual(tree(self.diag), before)
        empty = self.tmp / "empty"
        self.assertFalse(backup.preview(empty, self.out)["needs_replace"])
        self.assertFalse(empty.exists())

    def test_a_backup_that_was_changed_is_refused(self):
        def add_path(path):
            return lambda: self.edit_manifest(lambda m: m["files"].append({**m["files"][0], "path": path}))

        image = "screenshots/" + Path(self.shot).name
        damage = {
            "changed": lambda: (self.out / image).write_bytes(b"other"),
            "missing": (self.out / image).unlink,
            "no manifest": (self.out / backup.MANIFEST).unlink,
            "other kind": lambda: self.edit_manifest(lambda m: m.update(kind="else")),
            "newer schema": lambda: self.edit_manifest(lambda m: m.update(schema=99)),
            "no catalog": lambda: self.edit_manifest(lambda m: m.update(files=[f for f in m["files"] if f["path"] == image])),
            "not a list": lambda: self.edit_manifest(lambda m: m.update(files={"a": 1})),
            "outside": add_path("../../evil.png"),
            "token": add_path(token.TOKEN_NAME),
            "twice": add_path(image),
        }
        before = tree(self.diag)
        for name, act in damage.items():
            self.save()
            act()
            for run in (lambda: backup.preview(self.ws, self.out), lambda: backup.restore(self.ws, self.out, replace=True)):
                with self.assertRaises((ValueError, OSError), msg=name):
                    run()
            self.assertEqual(tree(self.diag), before, name)
            shutil.rmtree(self.out)

    @unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
    def test_links_are_not_followed(self):
        image = "screenshots/" + Path(self.shot).name
        self.save()
        same = self.tmp / "same.png"
        shutil.copyfile(self.out / image, same)
        (self.out / image).unlink()
        (self.out / image).symlink_to(same)
        with self.assertRaises(ValueError):
            backup.preview(self.ws, self.out)

    def test_a_failure_half_way_puts_the_old_files_back(self):
        self.save()
        self.add("only here")
        before, real = self.store_files(), os.replace

        def fail_on_catalog(src, dst):
            if Path(dst) == self.diag / store.CATALOG_NAME and Path(src).parent.name.startswith("restore-"):
                raise OSError("disk full")
            real(src, dst)

        with mock.patch.object(backup.os, "replace", fail_on_catalog), self.assertRaisesRegex(OSError, "disk full"):
            backup.restore(self.ws, self.out, replace=True)
        self.assertEqual(self.store_files(), before)
        self.assertEqual(list(self.diag.glob("restore-*")), [])


class Command(BackupCase):
    def test_backup_and_restore(self):
        before = self.store_files()
        said = self.cli("backup", "--out", str(self.out))
        for text in ("2 observations", "1 image", "personal data"):
            self.assertIn(text, said)
        target = self.tmp / "other"
        target.mkdir()
        args = ("restore", str(self.out), "--path", str(target))
        self.assertIn("Nothing was written", self.cli(*args))
        self.assertFalse((target / ".diagnostics").exists())
        self.assertIn("Restored", self.cli(*args, "--apply"))
        self.assertEqual(self.store_files(target), before)
        self.assertIn("--replace", self.cli(*args, "--apply", code=2))
        data = json.loads(self.cli(*args, "--apply", "--replace", "--json"))
        self.assertTrue(data["applied"])
        self.assertTrue(Path(data["kept"]).is_dir())

    def test_refusals(self):
        self.cli("backup", code=2)
        self.cli("restore", code=2)
        self.assertIn("--apply", self.cli("restore", str(self.out), "--replace", code=2))
        self.cli("restore", str(self.tmp / "none"), code=2)

    def test_the_store_link(self):
        repo = self.tmp / "repo"
        (repo / ".diagnostics").mkdir(parents=True)
        (repo / ".diagnostics" / "observation_store").write_text(self.ws.as_posix() + "\n", encoding="utf-8")
        self.assertIn("2 observations", self.cli("backup", "--out", str(self.out), cwd=repo))
        before = tree(self.diag)
        said = self.cli("restore", str(self.out), "--apply", "--replace", cwd=repo, code=2)
        self.assertIn("--path", said)
        self.assertEqual(tree(self.diag), before)


if __name__ == "__main__":
    unittest.main()
