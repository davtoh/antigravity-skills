#!/usr/bin/env python3
"""`POST /observations/{id}/screenshot/{n}/open` (OBS-049): who is refused, and the exact command per system.

`subprocess.Popen` is replaced in every test: none may open a real program."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
TESTS_DIR = Path(__file__).resolve().parent
for folder in (SCRIPTS_DIR, TESTS_DIR):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import observation_open as O
import observation_routes as R
import observation_store as S
import observation_token as T
import test_observation_screenshots as shots

PNG, b64 = shots.PNG, shots.b64
OPEN_ENV = {**shots.ENV, O.ALLOW_ENV: "1", T.REQUIRE_ENV: "1"}


class _OpenCase(shots._ShotCase):
    def setUp(self):
        super().setUp()
        self.headers = {**shots.JSON_H, T.HEADER: T.load_or_create(self.ws)}
        self.made = self.post({"png": b64(PNG)})[1]
        self.file = (self.ws / self.made["path"]).resolve()
        patcher = mock.patch.object(O.subprocess, "Popen")
        self.popen = patcher.start()
        self.popen.return_value.wait.return_value = 0
        self.addCleanup(patcher.stop)

    def ask(self, body=None, n=1, oid=None, env=OPEN_ENV, headers=None, host="127.0.0.1"):
        raw = body if isinstance(body, bytes) else json.dumps({"in": "app"} if body is None else body).encode()
        st, _, out = R.handle("POST", f"/observations/{oid or self.obs['id']}/screenshot/{n}/open", "",
                              self.headers if headers is None else headers, host, raw, self.ws, env)
        return st, json.loads(out)

    def refused(self, status, code, **kwargs):
        st, res = self.ask(**kwargs)
        self.assertEqual((st, res["error"]), (status, code), kwargs)
        self.popen.assert_not_called()
        return res["message"]

    def repoint(self, path):
        cat = S.load_catalog(self.ws)
        cat["observations"][0]["screenshots"][0]["path"] = path
        S.save_catalog(self.ws, cat)


class TestOpenRefusals(_OpenCase):
    def test_off_without_the_switch(self):
        for value in (None, "", "0", "true"):
            env = {k: v for k, v in OPEN_ENV.items() if k != O.ALLOW_ENV}
            if value is not None:
                env[O.ALLOW_ENV] = value
            self.assertIn(O.ALLOW_ENV, self.refused(403, "forbidden", env=env))

    def test_off_when_the_token_is_not_required(self):
        env = {k: v for k, v in OPEN_ENV.items() if k != T.REQUIRE_ENV}
        self.assertIn(T.REQUIRE_ENV, self.refused(403, "forbidden", env=env))

    def test_the_usual_gates_come_first(self):
        self.refused(401, "unauthorized", headers=shots.JSON_H)
        self.refused(403, "forbidden", host="10.0.0.5")
        self.refused(404, "not_found", env={k: v for k, v in OPEN_ENV.items() if k != R.ENABLE_ENV})

    def test_unknown_shot_or_placeholder(self):
        self.post({"tier": 5, "capture_failed": "no image"})
        for n, oid in ((2, None), (9, None), ("x", None), ("\u00b2", None), (1, "OBS-099")):
            self.refused(404, "not_found", n=n, oid=oid)

    def test_file_gone_from_disk(self):
        self.file.unlink()
        self.refused(404, "not_found")

    def test_catalog_path_outside_the_folder_or_not_an_image(self):
        folder = self.file.parent
        (self.ws / "secret.png").write_bytes(PNG)
        (folder / "run.command").write_text("x")
        (folder / "folder.png").mkdir()
        paths = ["secret.png", ".diagnostics/screenshots/../../secret.png", str(self.ws / "secret.png"),
                 ".diagnostics/screenshots", ".diagnostics/screenshots/run.command", ".diagnostics/screenshots/folder.png"]
        try:
            (folder / "link.png").symlink_to(self.ws / "secret.png")
            paths.append(".diagnostics/screenshots/link.png")
        except OSError:
            pass  # Windows without the symlink privilege
        for path in paths:
            self.repoint(path)
            self.refused(404, "not_found")

    def test_bad_bodies(self):
        self.refused(415, "unsupported_media_type", headers={T.HEADER: self.headers[T.HEADER]})
        self.refused(400, "invalid_json", body=b"{")
        self.refused(413, "payload_too_large", body=b" " * (S.MAX_RECORD_BYTES + 1))
        for body in ([], {}, {"in": "shell"}, {"in": ["app"]}, {"in": None}):
            self.refused(400, "invalid_record", body=body)


class TestOpenCommands(_OpenCase):
    def started(self, platform, where):
        with mock.patch.object(O.sys, "platform", platform), mock.patch.dict(O.os.environ, {"SystemRoot": r"C:\Windows"}):
            st, res = self.ask({"in": where, "path": "/etc/passwd"})
        self.assertEqual((st, res), (200, {"opened": True, "id": self.obs["id"], "n": 1, "in": where}))
        args, kwargs = self.popen.call_args
        self.assertFalse(kwargs.get("shell"))
        return args[0]

    def test_exact_command_per_system(self):
        file, folder, explorer = str(self.file), str(self.file.parent), O.ntpath.join(r"C:\Windows", "explorer.exe")
        rows = (("darwin", "app", ["open", file]), ("darwin", "folder", ["open", "-R", file]),
                ("win32", "app", [explorer, file]), ("win32", "folder", [explorer, "/select,", file]),
                ("linux", "app", ["xdg-open", file]), ("linux", "folder", ["xdg-open", folder]))
        for platform, where, expected in rows:
            self.assertEqual(self.started(platform, where), expected, (platform, where))

    def test_a_program_that_cannot_start_or_fails_at_once_is_reported(self):
        with mock.patch.object(O.sys, "platform", "linux"):
            self.popen.side_effect = FileNotFoundError("xdg-open")
            st, res = self.ask()
            self.assertEqual((st, res["error"]), (500, "open_failed"))
            self.assertNotIn(str(self.ws), res["message"])
            self.popen.side_effect = None
            self.popen.return_value.wait.return_value = 3
            self.assertEqual(self.ask()[1]["error"], "open_failed")

    def test_explorer_exit_code_is_ignored(self):
        self.popen.return_value.wait.return_value = 1  # explorer.exe answers 1 when it worked
        self.started("win32", "folder")

    def test_a_program_that_stays_open_does_not_hold_the_answer(self):
        self.popen.return_value.wait.side_effect = [subprocess.TimeoutExpired("open", 1), 0]
        self.started("linux", "app")


class TestOpenIsAnnounced(_OpenCase):
    def test_get_answer_says_whether_opening_is_allowed(self):
        no_token = {k: v for k, v in OPEN_ENV.items() if k != T.REQUIRE_ENV}
        for env, expected in ((OPEN_ENV, True), (no_token, False), (shots.ENV, False)):
            out = R.handle("GET", f"/observations/{self.obs['id']}/screenshot/1", "", self.headers, "127.0.0.1", b"", self.ws, env)[2]
            self.assertIs(json.loads(out)["open"], expected)


if __name__ == "__main__":
    unittest.main()
