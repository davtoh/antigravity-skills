#!/usr/bin/env python3
"""``regress_blobs`` gives the same answers as one ``git show`` per file, with one git process. Also ``ast_walk``."""

import ast
import unittest
from pathlib import Path
from unittest import mock

from _regress_fixtures import RepoCase, commit, needs_git, write
import ast_walk
import regress_blobs as blobs
from regress_refs import git

FILES = {"a.py": "x = 1\n", "with space.md": "one\ntwo", "sub/deep.txt": "caf\u00e9 \u2713\n", "empty": "", "looks missing": "HEAD:x missing\n"}


@needs_git
class TestBlobs(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        for rel, text in FILES.items():
            write(self.root, rel, text)
        (self.root / "crlf.txt").write_bytes(b"a\r\nb\rc\n")
        (self.root / "raw.bin").write_bytes(b"\xff\x00\n\xfe")
        self.sha = commit(self.root)
        self.paths = [*FILES, "crlf.txt", "raw.bin", "gone.py", "sub"]

    def one_by_one(self, root: Path, path: str) -> str | None:
        rc, out = git(root, "show", f"{self.sha}:./{path}")
        return out if rc == 0 else None

    def test_same_as_git_show_with_one_process(self) -> None:
        expected = {p: self.one_by_one(self.root, p) for p in self.paths}
        with mock.patch.object(blobs.subprocess, "run", wraps=blobs.subprocess.run) as run:
            blobs.prefetch(self.root, [(self.sha, p) for p in self.paths])
            self.assertEqual({p: blobs.show(self.root, self.sha, p) for p in self.paths if p != "sub"},
                             {p: text for p, text in expected.items() if p != "sub"})
            self.assertEqual(run.call_count, 1)
        self.assertEqual(blobs.show(self.root, self.sha, "sub"), expected["sub"], "a folder is still answered by git show")
        self.assertIsNone(expected["gone.py"])

    def test_paths_are_relative_to_a_root_inside_the_repo(self) -> None:
        self.assertEqual(blobs.show(self.root / "sub", self.sha, "deep.txt"), FILES["sub/deep.txt"])
        self.assertIsNone(blobs.show(self.root / "sub", self.sha, "a.py"))

    def test_a_ref_that_moves_is_read_again(self) -> None:
        self.assertEqual(blobs.show(self.root, "HEAD", "a.py"), "x = 1\n")
        write(self.root, "a.py", "x = 2\n")
        commit(self.root)
        self.assertEqual(blobs.show(self.root, "HEAD", "a.py"), "x = 2\n")
        self.assertEqual(blobs.show(self.root, self.sha, "a.py"), "x = 1\n")

    def test_without_the_batch_every_file_is_still_read(self) -> None:
        with mock.patch.object(blobs, "_parse", side_effect=ValueError("cut short")):
            self.assertEqual(blobs.show(self.root, self.sha, "a.py"), "x = 1\n")


class TestWalk(unittest.TestCase):
    def test_same_nodes_in_the_same_order_each_time(self) -> None:
        tree = ast.parse("def f(a, b=1):\n    return [x for x in a if x > b]\n\nclass C:\n    y = f(1)\n")
        for node in (tree, tree.body[0], tree):
            self.assertEqual(list(ast_walk.walk(node)), list(ast.walk(node)))


if __name__ == "__main__":
    unittest.main()
