#!/usr/bin/env python3
"""`observations pull` on the command line (questions, `--resolve`, listing) and random runs over several stores."""

import argparse
import contextlib
import io
import json
import random
import re
import unittest
from unittest import mock

import _obs_stub as stub
import brief
import observation_cli_remote as cli
import observation_pull as pull
import observation_store as store
from test_observation_pull_choice import ChoiceBase


class TestCommandLine(ChoiceBase):
    def run_cli(self, *flags, answers=None):
        """`answers` simulates a terminal; an exception in it is raised by the prompt."""
        parser = argparse.ArgumentParser()
        cli.add_flags(parser)
        for flag in ("--status", "--kind"):
            parser.add_argument(flag)
        parser.add_argument("--json", action="store_true")
        out = io.StringIO()
        with stub.StubServer(self.b) as srv, contextlib.redirect_stdout(out), \
                mock.patch.object(cli, "_interactive", return_value=answers is not None), \
                mock.patch("builtins.input", side_effect=answers or AssertionError("asked without a terminal")):
            code = cli.HANDLERS["pull"](self.a, parser.parse_args(["--url", srv.url, *flags]))
        return code, out.getvalue()

    def test_without_a_terminal_lists_both_texts_and_a_command(self):
        self.both_edited()
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn('"mine"', out)
        self.assertIn('"theirs"', out)
        spec = re.search(r"--resolve (OBS-001=)<ours\|theirs\|both>(@[0-9a-f]{8})", out)
        code, out = self.run_cli("--resolve", spec[1] + "theirs" + spec[2])
        self.assertEqual((code, self.messages(self.a)), (0, {"OBS-001": "theirs"}))

    def test_brief_lists_both_texts_and_never_asks(self):
        self.both_edited()
        with stub.StubServer(self.b) as srv:
            report = brief.build(self.a, pull_url=srv.url)
        lines = "\n".join(next(s for s in report["sections"] if s["key"] == "observations")["lines"])
        for text in ('"mine"', '"theirs"', "--resolve OBS-001="):
            self.assertIn(text, lines)

    def test_json_never_asks(self):
        self.both_edited()
        with mock.patch.object(cli.sys, "stdin", mock.Mock(isatty=lambda: True)):
            code, out = self.run_cli("--json")
        self.assertEqual((code, len(json.loads(out)["conflicts"])), (0, 1))

    def test_terminal_asks_until_valid_and_applies(self):
        self.both_edited()
        code, out = self.run_cli(answers=["", "x", "T"])
        self.assertEqual((code, self.messages(self.a)), (0, {"OBS-001": "theirs"}))

    def test_terminal_skip_still_saves_the_rest(self):
        self.both_edited()
        self.add(self.b, "new one")
        code, _ = self.run_cli(answers=["s"])
        self.assertEqual((code, sorted(self.messages(self.a).values())), (0, ["mine", "new one"]))

    def test_interrupt_writes_nothing(self):
        for stop in (KeyboardInterrupt, EOFError):
            with self.subTest(stop=stop):
                self.a, self.b = self._ws(), self._ws()
                self.both_edited()
                self.add(self.b, "new one")
                code, out = self.run_cli(answers=[stop])
                self.assertEqual((code, self.messages(self.a)), (1, {"OBS-001": "mine"}))
                self.assertIn("nothing written", out)

    def test_malformed_resolve_is_a_usage_error(self):
        for bad in ("OBS-001", "OBS-001=mine@12345678", "OBS-001=ours", "=ours@12345678"):
            self.assertEqual(self.run_cli("--resolve", bad)[0], 2)

    def test_control_characters_from_the_source_are_not_printed(self):
        self.both_edited()
        self.edit(self.b, "x\x1b[2J\x9b2Jy\u202e")
        out = self.run_cli()[1]
        for char in "\x1b\x9b\u202e":
            self.assertNotIn(char, out)


class TestRandomRuns(ChoiceBase):
    """Stores with and without history, pulling in any order: wording changes only to a descendant, or by choice."""

    def wording(self, ws):
        found = {}
        for e in store.load_catalog(ws)["observations"]:
            found[e["message"].split()[0]] = (e["message"], tuple(x["selector"] for x in e["elements"]))
        return found

    def test_no_edit_is_ever_lost_silently(self):
        def local_get(url, timeout, token=None):
            path = url.split("/api/diagnostics", 1)[1].split("?")[0]
            status, headers, body = stub.R.handle("GET", path, "status=all&limit=200", {}, "127.0.0.1", b"", self.source, stub.ENV_ON)
            self.assertEqual(status, 200)
            return json.loads(body), {k.lower(): v for k, v in headers.items()}
        with mock.patch.object(pull, "get_json", local_get):
            for seed in range(40):
                with self.subTest(seed=seed):
                    self.one_run(random.Random(seed))

    def one_run(self, rnd):
        stores = [self._ws() for _ in range(3)]
        self.element(stores[0], "f0 start", "#s")
        known = {ws: {} for ws in stores}  # wording -> edits it was built on
        known[stores[0]]["f0"] = (self.wording(stores[0])["f0"], frozenset())
        for step in range(25):
            ws = rnd.choice(stores)
            if rnd.random() < 0.45 and known[ws]:
                entry = store.load_catalog(ws)["observations"][0]
                store.patch_observation(ws, entry["id"], rnd.choice([
                    {"message": f"f0 text{step}"}, {"message": f"f0 {10000 + step}"},
                    {"elements": entry["elements"] + [{"selector": f"#e{step}"}]}]))
                known[ws]["f0"] = (self.wording(ws)["f0"], known[ws]["f0"][1] | {step})
                if rnd.random() < 0.2:
                    self.strip(ws, "revisions", "same_wording")
                continue
            self.source = rnd.choice([s for s in stores if s is not ws])
            if not known[self.source]:
                continue
            res = pull.pull(ws, "http://127.0.0.1:1")
            theirs, mine, now = known[self.source]["f0"], known[ws].get("f0"), self.wording(ws)["f0"]
            if mine and mine[1] - theirs[1] and now != mine[0]:
                self.fail(f"step {step}: local edits {mine[1] - theirs[1]} replaced without asking")
            if mine and theirs[1] - mine[1] and now not in (theirs[0],) and not res["conflicts"]:
                self.fail(f"step {step}: edits {theirs[1] - mine[1]} at the source neither taken nor listed")
            if now == theirs[0]:
                known[ws]["f0"] = (now, theirs[1] | (mine[1] if mine and mine[0] == now else frozenset()))


if __name__ == "__main__":
    unittest.main()
