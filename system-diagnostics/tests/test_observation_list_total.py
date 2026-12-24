"""A list that is cut says so: `observations list`, `GET /observations` and the HUD drawer name how many there are in all."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_observation_hud_capture import _chrome_available
from test_observation_hud_capture_xml import HudPageMixin  # puts scripts/ on sys.path

import observation_routes as routes  # noqa: E402
import observation_store as store  # noqa: E402

DIAGNOSE = Path(__file__).resolve().parent.parent / "scripts" / "diagnose.py"
NOTE = "20 of 23 shown; use --limit 0 for all"


class CutLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(td.cleanup)
        cls.ws = Path(td.name).resolve()
        for i in range(23):
            store.add_observation(cls.ws, {"kind": "idea" if i < 3 else "note", "message": f"entry {i}"})

    def cli(self, *args):
        env = {k: v for k, v in os.environ.items() if k != "FRONTIER_OBS_STORE"}
        res = subprocess.run([sys.executable, str(DIAGNOSE), "observations", "list", *args], cwd=self.ws, env=env,
                             capture_output=True, text=True, encoding="utf-8", check=True)
        return res.stdout.splitlines(), res.stderr

    def test_cli_names_the_total(self):
        out, _ = self.cli()
        self.assertEqual((len(out), out[-1]), (21, NOTE))

    def test_cli_json_keeps_stdout_a_plain_list(self):
        out, err = self.cli("--json")
        self.assertEqual(len(json.loads("\n".join(out))), 20)
        self.assertIn(NOTE, err)

    def test_cli_is_quiet_when_nothing_is_cut(self):
        for args, rows in ((("--limit", "0"), 23), (("--limit", "23"), 23), (("--kind", "idea"), 3)):
            out, err = self.cli(*args)
            self.assertEqual(len(out), rows, args)
            self.assertNotIn("shown", err + out[-1], args)

    def test_route_total_counts_the_filtered_entries(self):
        for query, expected in (("limit=5", (5, 23, True)), ("limit=2&kind=idea", (2, 3, True)), ("limit=3&kind=idea", (3, 3, False))):
            body = json.loads(routes.handle("GET", "/observations", query, {}, "127.0.0.1", workspace=self.ws, env={routes.ENABLE_ENV: "1"})[2])
            self.assertEqual((body["count"], body["total"], body["truncated"]), expected, query)


# Open the drawer on a fake store that sends 50 rows plus the given fields, then search; returns [status, badge, status while searching].
DRAWER = """(async () => { const H = window.__FRONTIER_HUD__, q = (s) => H.panelEl.querySelector(s);
  const rows = Array.from({ length: 50 }, (_, i) => ({ id: 'OBS-' + (100 + i), kind: 'note', status: 'open', message: 'm' + i }));
  H.rawFetch = async () => ({ status: 200, json: async () => Object.assign({ count: 50, observations: rows }, %s) });
  H.toggleDrawer(true); await new Promise(k => setTimeout(k, 150));
  const said = q('[data-a=dstatus]').textContent, badge = q('[data-a=qcount]').textContent, box = q('[data-da=search]');
  box.value = 'm49'; box.dispatchEvent(new Event('input', { bubbles: true }));
  return [said, badge, q('[data-a=dstatus]').textContent]; })()"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class DrawerNamesTheTotal(HudPageMixin, unittest.TestCase):
    def test_total_from_the_store(self):
        self.assertEqual(self._run(DRAWER % "{ total: 58, truncated: true }")[0],
                         ["50 of 58 active", "(58)", "1/50 matching (searched only the 50 loaded of 58 active)"])

    def test_older_store_without_total(self):
        self.assertEqual(self._run(DRAWER % "{ truncated: true }")[0],
                         ["50+ active", "(50+)", "1/50 matching (searched only the 50 loaded of 50+ active)"])

    def test_nothing_cut(self):
        self.assertEqual(self._run(DRAWER % "{ total: 50, truncated: false }")[0], ["50 active", "(50)", "1/50 matching"])


if __name__ == "__main__":
    unittest.main()
