#!/usr/bin/env python3
"""Chrome-gated OBS-055, OBS-056: the drawer filters by project, page and text in the store, so an entry outside the 50 loaded is
found. Real bundle, real store routes on a temporary store; an older store (no `projects` in its answer) is a fake one."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
import observation_projects as projects  # noqa: E402
import observation_store as store  # noqa: E402
from _obs_stub import StubServer  # noqa: E402
from test_observation_hud_capture import _chrome_available  # noqa: E402
from test_observation_hud_feedback_dom import FeedbackProbe  # noqa: E402
from test_observation_projects import PAGE_KEYS  # noqa: E402

FAR = "https://stage.example.test"
HUD_AT = "window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/api/diagnostics/observation'"
BOOT = """(() => { const H = window.H = window.__FRONTIER_HUD__, d = H.drawerEl; window.q = s => d.querySelector(s);
  const list = window.lists = [], send = H.rawFetch || fetch; H.rawFetch = (u, o) => { if (u.includes('/observations?')) list.push(u); return send.call(window, u, o); };
  window.nap = ms => new Promise(r => setTimeout(r, ms || 60));
  window.until = async f => { for (let i = 0; i < 200 && !f(); i++) await nap(25); return !!f(); };
  window.says = () => q('[data-a=dstatus]').textContent;
  window.ids = () => [...d.querySelectorAll('[data-obs-id]')].map(c => c.getAttribute('data-obs-id'));
  window.place = id => { const e = q(`[data-obs-id=${id}] [data-da=place]`); return [e.textContent, e.title]; };
  window.choose = (da, v) => { const e = q(`[data-da=${da}]`); e.value = v; e.dispatchEvent(new Event('change', { bubbles: true })); };
  window.type = v => { const e = q('[data-da=search]'); e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); };
  window.look = () => ({ n: ids().length, first: ids()[0], says: says(), project: q('[data-da=project]').value, page: q('[data-da=page]').value,
    query: q('[data-da=search]').value, status: q('[data-da=filter]').value, all: q('[data-da=project-all]').className.includes('active'),
    badge: H.panelEl.querySelector('[data-a=qcount]').textContent });
  return true; })()"""
START = "(async () => { H.toggleDrawer(true); await until(() => /active/.test(says())); return look(); })()"
OPTIONS = "['project', 'page'].map(a => [...q(`[data-da=${a}]`).options].map(o => o.textContent))"
ALL = "(async () => { q('[data-da=project-all]').click(); await until(() => /of 62/.test(says())); return look(); })()"
FIND_TEXT = "(async () => { type('needle'); const now = says(); await until(() => /matching/.test(says())); return [now, look()]; })()"
FIND_PAGE = "(async () => { type(''); await until(() => /of 62/.test(says())); choose('page', '/old'); await until(() => /matching/.test(says())); return look(); })()"
OTHER = "(async () => { choose('project', 'Tool'); await until(() => /Tool/.test(says())); return look(); })()"
KEPT = """(async () => { q('[data-obs-id=OBS-002] [data-da=select]').click(); q('[data-obs-id=OBS-002] [data-da=dismiss]').click();
  await until(() => !ids().includes('OBS-002')); const said = says(); q('[data-da=undo]').click(); await until(() => ids().includes('OBS-002')); return said; })()"""
JUMP = """(async () => { choose('project', 'My app'); await until(() => /My app/.test(says())); type('OBS-062'); await until(() => ids().length === 1);
  q('[data-obs-id=OBS-062] [data-da=jump-rel]').click(); const done = await until(() => q('[data-obs-id=OBS-001][data-highlight]'));
  return [done, document.activeElement === q('[data-obs-id=OBS-001]'), look()]; })()"""
JUMP_SEEN = """(async () => { type(''); choose('filter', 'active'); choose('project', 'My app'); await until(() => /My app/.test(says()) && ids().includes('OBS-061')); const n = lists.length;
  q('[data-obs-id=OBS-062] [data-da=jump-rel][data-id=OBS-061]').click(); await nap(); return [!!q('[data-obs-id=OBS-061][data-highlight]'), lists.length - n, look().project]; })()"""
JUMP_GONE = """(async () => { const c = q('[data-obs-id=OBS-062] [data-da=jump-rel]'); c.setAttribute('data-id', 'OBS-999'); c.click();
  await until(() => /not in this store/.test(says())); return says(); })()"""
KEYS = "%s.map(k => H.drawerUi.pageKey({ page_path: k }))"
BURST = """(async () => { q('[data-da=project-all]').click(); choose('filter', 'active'); type(''); await until(() => /of 62/.test(says())); const n = lists.length;
  for (const t of ['n', 'ne', 'need', 'needle']) { type(t); await nap(20); } await until(() => /matching/.test(says())); return [lists.length - n, ids()]; })()"""
SLOW = "(async () => { type('slow'); await nap(400); type('needle'); await until(() => /matching/.test(says())); return [ids(), says()]; })()"
AFTER_SLOW = "(async () => { await nap(300); return [ids(), says()]; })()"
BROKEN = "(async () => { type(''); await H.refreshDrawer(); return [ids().length, says()]; })()"
# The same HUD on a store that ignores the filters and sends no `projects`.
OLDER = """(async () => { if (H.stopRequestPolling) H.stopRequestPolling();
  const rows = [['OBS-003', '/a'], ['OBS-002', '/b'], ['OBS-001', '/a']].map(r => ({ id: r[0], page_path: r[1], kind: 'note', status: 'open', message: 'm' + r[0] }));
  let asked = 0; H.rawFetch = async u => { if (String(u).includes('/observations?')) asked++; return { status: 200, json: async () => ({ observations: rows, count: 3 }) }; };
  await H.refreshDrawer(); const row = q('[data-da=project-row]').getBoundingClientRect().height, before = asked;
  type('obs-002'); const found = [ids(), says()]; type(''); choose('page', '/a'); await nap(350); return [row, found, ids(), says(), asked - before]; })()"""


def fill(ws, here):
    """62 active entries: the oldest is the only match for its text and page; 001-002 are of Tool, 003-062 of the page's site."""
    def add(message, site, page, **more):
        return store.add_observation(ws, {"kind": "note", "message": message, "site": site, "page_path": page, **more})[0]["id"]
    add("the needle", FAR, "/old")
    add("second", FAR, "/a")
    for n in range(3, 62):
        add(f"card {n}", here, "/a")
    add("linked", here, "/a", related_ids=["OBS-001", "OBS-061"])
    projects.save_rules(ws, {here: "My app", FAR: "Tool"})


class ProjectsProbe(FeedbackProbe):
    """Drives the page once, on a temporary store, and leaves what it saw in `cls.out`."""

    @classmethod
    def setUpClass(cls):
        td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(td.cleanup)
        cls.ws, cls.release = Path(td.name).resolve(), threading.Event()
        cls.stub = StubServer(cls.ws, cls._answer)
        cls.stub.__enter__()
        cls.addClassCleanup(cls.stub.__exit__)
        cls.addClassCleanup(cls.release.set)
        cls.here = cls.stub.url
        cls._fill()
        super().setUpClass()

    @classmethod
    def _fill(cls):
        fill(cls.ws, cls.here)

    @classmethod
    def _answer(cls, method, rel, query, headers, body, default):
        if rel == "/__outside__":
            return 200, {"Content-Type": "text/html"}, b"<!doctype html><title>page</title><body></body>"
        if "q=slow" in query:
            cls.release.wait(30)
        return None

    @classmethod
    async def _probe(cls, cdp):
        cls.cdp = cdp
        await cdp.send("Page.enable")
        await cdp.send("Page.navigate", {"url": cls.here + "/page"})
        await cls._ev("new Promise(r => { const t = setInterval(() => { if (location.pathname === '/page' && document.body) { clearInterval(t); r(1); } }, 20); })")
        await cls._ev(HUD_AT)
        await cls._ev(observation_assets.hud_bundle())
        await cls._ev(BOOT)
        out = {"start": await cls._ev(START), "options": await cls._ev(OPTIONS), "one_site": await cls._ev("place('OBS-062')")}
        out["all"] = await cls._ev(ALL)
        out["text"] = await cls._ev(FIND_TEXT)
        out["page"] = await cls._ev(FIND_PAGE)
        out["other"] = await cls._ev(OTHER)
        out["kept"] = await cls._ev(KEPT)
        out["jump"] = await cls._ev(JUMP)
        out["two_sites"] = await cls._ev("(async () => { type('ed'); await until(() => ids().length === 2); return [place('OBS-001'), place('OBS-062')]; })()")
        out["jump_seen"] = await cls._ev(JUMP_SEEN)
        out["jump_gone"] = await cls._ev(JUMP_GONE)
        out["keys"] = await cls._ev(KEYS % json.dumps([k for k, _ in PAGE_KEYS]))
        out["burst"] = await cls._ev(BURST)
        out["slow"] = [await cls._ev(SLOW)]
        cls.release.set()
        out["slow"].append(await cls._ev(AFTER_SLOW))
        (cls.ws / ".diagnostics" / projects.RULES_NAME).write_text("{", encoding="utf-8")
        out["broken"] = await cls._ev(BROKEN)
        out["older"] = await cls._ev(OLDER)
        return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudProjects(ProjectsProbe, unittest.TestCase):
    def test_starts_on_the_project_of_the_page_and_the_badge_counts_every_active_entry(self):
        start = self.out["start"]
        self.assertEqual((start["project"], start["n"], start["says"]), ("My app", 50, "50 of 60 active in My app"))
        self.assertEqual((start["badge"], start["all"]), ("(62)", False))
        self.assertEqual(self.out["options"], [["All projects", "My app (60)", "Tool (2)", "Unsorted (0)"], ["All pages", "/a"]])

    def test_all_shows_every_project(self):
        shown = self.out["all"]
        self.assertEqual((shown["project"], shown["says"], shown["all"], shown["badge"]), ("", "50 of 62 active", True, "(62)"))

    def test_text_and_page_find_an_entry_that_is_not_loaded(self):
        while_waiting, found = self.out["text"]
        self.assertEqual(while_waiting, "Searching...")
        for seen in (found, self.out["page"]):
            self.assertEqual((seen["n"], seen["first"], seen["says"], seen["badge"]), (1, "OBS-001", "1 matching, active", "(62)"))
        self.assertEqual(self.out["page"]["page"], "/old")

    def test_another_project_clears_the_page_filter(self):
        other = self.out["other"]
        self.assertEqual((other["project"], other["page"], other["n"], other["says"]), ("Tool", "all", 2, "2 active in Tool"))

    def test_an_action_message_stays_while_filtered(self):
        self.assertIn("Dismissed OBS-002", self.out["kept"])

    def test_jump_to_an_entry_that_is_not_loaded(self):
        done, focused, seen = self.out["jump"]
        self.assertEqual((done, focused), (True, True))
        self.assertEqual((seen["project"], seen["page"], seen["status"], seen["query"]), ("", "all", "all", "OBS-001"))

    def test_jump_to_an_entry_in_view_keeps_the_filters_and_a_missing_one_is_named(self):
        self.assertEqual(self.out["jump_seen"], [True, 0, "My app"])
        self.assertEqual(self.out["jump_gone"], "OBS-999 is not in this store")

    def test_card_shows_the_host_only_with_more_than_one_site(self):
        text, title = self.out["one_site"]
        self.assertEqual((text, title), ("/a", f"{self.here}/a\nProject: My app"))
        far, near = self.out["two_sites"]
        self.assertEqual(far, ["stage.example.test/old", f"{FAR}/old\nProject: Tool"])
        self.assertEqual(near[0], self.here.split("//")[1] + "/a")

    def test_page_keys_match_the_store(self):
        self.assertEqual(self.out["keys"], [key for _, key in PAGE_KEYS])

    def test_typing_asks_the_store_once_and_a_late_answer_is_dropped(self):
        self.assertEqual(self.out["burst"], [1, ["OBS-001"]])
        self.assertEqual(self.out["slow"], [[["OBS-001"], "1 matching, active"]] * 2)

    def test_a_damaged_rules_file_still_lists_and_is_named(self):
        shown, says = self.out["broken"]
        self.assertEqual(shown, 50)
        self.assertIn("cannot read observation_projects.json", says)

    def test_an_older_store_has_no_project_row_and_filters_what_is_loaded(self):
        row, (found, says), by_page, page_says, asked = self.out["older"]
        self.assertEqual((row, found, says), (0, ["OBS-002"], "1/3 matching"))
        self.assertEqual((by_page, page_says, asked), (["OBS-003", "OBS-001"], "2/3 matching", 0))


if __name__ == "__main__":
    unittest.main()
