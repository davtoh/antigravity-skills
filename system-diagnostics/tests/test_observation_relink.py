"""`observations relink`: stored commit ids that no branch contains get the same commit under its new id."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
DIAGNOSE = str(SCRIPTS / "diagnose.py")
sys.path.insert(0, str(SCRIPTS))

import observation_store as store  # noqa: E402
from _regress_fixtures import commit, git, make_repo, needs_git, write  # noqa: E402


class _RewrittenProject(unittest.TestCase):
    """A project whose fix commit was rewritten (same subject and changes, new id) and a store outside it."""

    def setUp(self) -> None:
        self.project = make_repo()
        self.addCleanup(shutil.rmtree, self.project, True)
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name).resolve()
        write(self.project, "a.txt", "one\n")
        self.first = commit(self.project, "init")
        write(self.project, "a.txt", "one\ntwo\n")
        self.old = commit(self.project, "fix: save works")

    def rewrite(self, text: str = "one\ntwo\n", subject: str = "fix: save works") -> str:
        """Replace the fix with a new commit on a changed history, as a rebase does."""
        git(self.project, "reset", "-q", "--hard", self.first)
        write(self.project, "b.txt", "other\n")
        commit(self.project, "chore: other")
        write(self.project, "a.txt", text)
        return commit(self.project, subject)

    def observe(self, message: str, **fields: str) -> str:
        entry, _ = store.add_observation(self.ws, {"kind": "note", "page_path": "/app/page", "message": message})
        catalog = store.load_catalog(self.ws)
        next(e for e in catalog["observations"] if e["id"] == entry["id"]).update(fields)
        store.save_catalog(self.ws, catalog)
        return str(entry["id"])

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, DIAGNOSE, "observations", "relink", *args, "--path", str(self.ws), "--repo", str(self.project)],
                              capture_output=True, text=True, encoding="utf-8")

    def report(self, *args: str) -> dict:
        done = self.cli("--json", *args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def field(self, oid: str, name: str = "linked_commit") -> str:
        return str(store.get_observation(self.ws, oid)[name])

    def catalog_bytes(self) -> bytes:
        return (self.ws / ".diagnostics" / store.CATALOG_NAME).read_bytes()


@needs_git
class RelinkWriteTests(_RewrittenProject):
    def test_dry_run_proposes_the_rewritten_commit_and_writes_nothing(self) -> None:
        oid = self.observe("a", linked_commit=self.old[:7])
        new, before = self.rewrite(), self.catalog_bytes()
        out = self.report()
        self.assertEqual([(r["from"], r["to"], r["ids"]) for r in out["relink"]], [(self.old[:7], new[:7], [oid])])
        self.assertFalse(out["applied"])
        self.assertEqual(self.catalog_bytes(), before)
        self.assertIn("--apply", self.cli().stdout)

    def test_apply_then_undo_restores_every_field(self) -> None:
        oid = self.observe("a", linked_commit=self.old[:7], base_commit=f"pending:{self.old[:7]}")
        new = self.rewrite()
        self.assertTrue(self.report("--apply")["applied"])
        self.assertEqual((self.field(oid), self.field(oid, "base_commit")), (new[:7], f"pending:{new[:7]}"))
        self.assertIn("relink", store.get_observation(self.ws, oid)["history"][-1]["note"])
        self.assertEqual(self.report("--undo")["undone"], 2)
        self.assertEqual((self.field(oid), self.field(oid, "base_commit")), (self.old[:7], f"pending:{self.old[:7]}"))
        self.assertEqual(self.cli("--undo").returncode, 1, "nothing left to undo")

    def test_undo_keeps_a_value_changed_after_the_relink(self) -> None:
        oid = self.observe("a", linked_commit=self.old[:7])
        self.rewrite()
        self.report("--apply")
        store.update_status(self.ws, oid, "dismissed", linked_commit="abcdef1")
        self.assertEqual(self.report("--undo")["undone"], 0)
        self.assertEqual(self.field(oid), "abcdef1")


@needs_git
class RelinkMatchTests(_RewrittenProject):
    def test_two_candidates_are_listed_and_never_chosen(self) -> None:
        oid = self.observe("a", linked_commit=self.old[:7])
        first = self.rewrite()
        git(self.project, "branch", "other", first)
        git(self.project, "reset", "-q", "--hard", self.first)
        write(self.project, "c.txt", "third\n")
        commit(self.project, "chore: third")
        write(self.project, "a.txt", "one\ntwo\n")
        second = commit(self.project, "fix: save works")
        out = self.report("--apply")
        self.assertEqual(out["relink"], [])
        self.assertEqual(sorted(out["ambiguous"][0]["candidates"]), sorted([first[:7], second[:7]]))
        self.assertEqual(out["ambiguous"][0]["on_current_branch"], [second[:7]])
        self.assertEqual(self.field(oid), self.old[:7])

    def test_same_subject_with_other_changes_is_not_a_match(self) -> None:
        self.observe("a", linked_commit=self.old[:7])
        self.rewrite(text="one\nsomething else\n")
        out = self.report()
        self.assertEqual((out["relink"], out["unmatched"][0]["from"]), ([], self.old[:7]))

    def test_changes_that_differ_only_in_indentation_are_not_a_match(self) -> None:
        self.observe("a", linked_commit=self.old[:7])
        self.rewrite(text="one\n    two\n")
        self.assertEqual(self.report()["relink"], [])

    def test_same_change_at_another_line_is_a_match(self) -> None:
        base = "".join(f"line {n}\n" for n in range(20))
        write(self.project, "long.txt", base)
        first = commit(self.project, "add long")
        write(self.project, "long.txt", base + "end\n")
        old = commit(self.project, "fix: end")
        git(self.project, "reset", "-q", "--hard", first)
        write(self.project, "long.txt", "new top\n" + base)
        commit(self.project, "chore: top")
        write(self.project, "long.txt", "new top\n" + base + "end\n")
        new = commit(self.project, "fix: end")
        self.observe("a", linked_commit=old[:7])
        self.assertEqual([r["to"] for r in self.report()["relink"]], [new[:7]])

    def test_undo_record_survives_an_unreadable_store_and_a_damaged_record_is_an_error(self) -> None:
        oid = self.observe("a", linked_commit=self.old[:7])
        self.rewrite()
        self.report("--apply")
        path, good = self.ws / ".diagnostics" / store.CATALOG_NAME, self.catalog_bytes()
        path.write_bytes(good[:40])
        self.assertEqual(self.cli("--undo").returncode, 2)
        path.write_bytes(good)
        self.assertEqual(self.report("--undo")["undone"], 1)
        self.assertEqual(self.field(oid), self.old[:7])
        for bad in ('[["x"]]', '{}', '[[{"id": "OBS-001"}]]'):
            (self.ws / ".diagnostics" / "observation_relink_undo.json").write_text(bad, encoding="utf-8")
            done = self.cli("--undo")
            self.assertEqual((done.returncode, "Traceback" in done.stderr), (2, False), bad)

    def test_same_changes_with_another_subject_is_not_a_match(self) -> None:
        self.observe("a", linked_commit=self.old[:7])
        self.rewrite(subject="fix: something different")
        self.assertEqual(self.report()["relink"], [])

    def test_commits_on_a_branch_unknown_ids_and_other_repos(self) -> None:
        self.observe("on a branch", linked_commit=self.first[:7])
        unknown = self.observe("unknown", linked_commit="abcdef1")
        self.observe("elsewhere", linked_commit=self.old[:7], commit_repo="example.test/team/other")
        self.rewrite()
        out = self.report()
        self.assertEqual((out["relink"], out["other_repo"]), ([], 1))
        self.assertEqual([(r["from"], r["ids"]) for r in out["unknown"]], [("abcdef1", [unknown])])

    def test_repo_that_is_not_a_repository_is_a_usage_error(self) -> None:
        self.observe("a", linked_commit=self.old[:7])
        done = subprocess.run([sys.executable, DIAGNOSE, "observations", "relink", "--path", str(self.ws), "--repo", str(self.ws)],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 2, done.stdout)


@needs_git
class RelinkLinkedStoreTests(_RewrittenProject):
    """Run inside the project, whose store link names another folder, without `--path`."""

    def here(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "FRONTIER_OBS_STORE": str(self.ws)}
        return subprocess.run([sys.executable, DIAGNOSE, "observations", "relink", *args], cwd=self.project, env=env,
                              capture_output=True, text=True, encoding="utf-8")

    def test_names_the_linked_store_and_a_command_that_works(self) -> None:
        self.observe("a", linked_commit=self.old[:7])
        self.rewrite()
        before = self.catalog_bytes()
        done = self.here("--apply")
        self.assertEqual((done.returncode, self.catalog_bytes()), (0, before), "writing to it needs --path")
        self.assertIn(self.ws.as_posix(), done.stdout)
        command = next(ln.strip() for ln in done.stdout.splitlines() if "--path" in ln and "relink" in ln and "diagnose.py" in ln)
        self.assertTrue(command.endswith("--apply"), command)
        if os.name != "nt":
            again = subprocess.run(command, shell=True, cwd=self.project, capture_output=True, text=True, encoding="utf-8")
            self.assertIn("Relinked 1 field(s)", again.stdout, again.stderr)

    def test_json_stays_plain_and_an_explicit_path_adds_no_note(self) -> None:
        self.observe("a", linked_commit=self.old[:7])
        done = self.here("--json")
        self.assertEqual(json.loads(done.stdout)["checked"], 0)
        self.assertIn("linked store", done.stderr)
        self.assertNotIn("linked store", (r := self.here("--path", str(self.project))).stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
