#!/usr/bin/env python3
"""Chrome-gated OBS-012, OBS-014, OBS-018: link several IDs at once from the drawer card and the dialog (Enter, suggestion, button),
every drawer button has a title, and screenshot pills explain themselves on keyboard focus. Real bundle, real keyboard."""
import json
import sys
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
import observation_fields  # noqa: E402
from cdp_transport import CDPSession, connect_ws  # noqa: E402
from test_observation_hud_capture import _chrome_available  # noqa: E402
from test_observation_hud_feedback_dom import FeedbackProbe  # noqa: E402

# A fake store with five cards; `refuse` refuses PATCH, `gate` holds it.
BOOT = """(() => { const H = window.H = window.__FRONTIER_HUD__; window.q = s => H.panelEl.querySelector(s);
  const card = (n, x) => Object.assign({ id: 'OBS-00' + n, kind: 'note', status: 'open', message: 'card ' + n, page_path: '/', related_ids: [], screenshots: [], elements: [] }, x);
  const net = window.net = { patches: [], posts: [], refuse: false, gate: null, cards: [card(1), card(2), card(3), card(4), card(5)] };
  H.rawFetch = async (url, o) => { const reply = (status, body) => ({ status, json: async () => body });
    const hit = net.cards.find(c => url.endsWith('/' + c.id));
    if (o.method === 'PATCH') { const body = JSON.parse(o.body); net.patches.push(body); if (net.gate) await net.gate;
      if (net.refuse) return reply(500, { message: 'disk full' }); Object.assign(hit, body); return reply(200, hit); }
    if (o.method === 'POST') { net.posts.push(JSON.parse(o.body)); return reply(201, { id: 'OBS-009' }); }
    return reply(200, Object.assign({}, hit, { observations: net.cards.map(c => Object.assign({}, c)), count: 5 })); };
  window.nap = () => new Promise(r => setTimeout(r, 60));
  window.rels = () => net.cards[0].related_ids;
  window.says = () => q('[data-a=dstatus]').textContent;
  window.field = () => q('[data-obs-id=OBS-001] [data-da=rel-input]');
  window.choose = (inp, v) => { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); };
  return true; })()"""
OPEN = "(async () => { H.drawerState.selectedId = 'OBS-001'; H.toggleDrawer(true); await nap(); field().focus(); return true; })()"
PARSE = """[H.parseIds('obs-1, OBS-2;OBS-3  obs-1\\nfoo,OBS-x'), H.parseIds(' ,; '), H.MAX_RELATED,
  H.planLinks(Array.from({ length: 32 }, (_, i) => 'OBS-' + (i + 1)).join(' '), [], '').notes]"""
# Every state a card can be drawn in, so that every drawer button exists at least once.
TITLES = """(async () => { const tr = n => ({ recording_id: 'rec-' + n, count: 1 }), seen = {}, bare = [];
  const full = { related_ids: ['OBS-002'], elements: [{ selector: '#a' }], screenshots: [{ n: 1, tier: 1, path: 'p.png', failures: [] }] };
  const look = () => H.drawerEl.querySelectorAll('button,summary').forEach(b => { seen[b.getAttribute('data-da')] = 1; if (!b.title) bare.push(b.outerHTML); });
  H.upShots = { 'OBS-001': [{ shot: { tier: 1 }, state: 'error', why: 'x' }] };
  for (const extra of [{ status: 'open', traces: [tr(1), tr(2)] }, { status: 'open', traces: [], recording_id: 'rec-9' }, { status: 'resolved', traces: [] }]) {
    Object.assign(net.cards[0], full, extra); await H.refreshDrawer(true); look(); }
  Object.assign(net.cards[0], { status: 'open' }); await H.refreshDrawer(true);
  q('[data-obs-id=OBS-001] [data-da=delete]').click(); look();
  q('[data-obs-id=OBS-001] [data-da=dismiss]').click(); await nap(); look();
  H.upShots = {}; return { bare, seen: Object.keys(seen).sort() }; })()"""
HELP = """(() => { const h = H.drawerUi.shotHelp; return [
  h({ n: 1, tier: 1, path: 'a.png', failures: [] }),
  h({ n: 2, tier: 2, path: 'b.png', failures: ['tier1: tainted cross-origin media', 'tainted img https://x.test/a.png'] }),
  h({ n: 3, tier: 5, path: null, failures: [], capture_failed: 'attempt1: tier1: svg_decode_failed' }),
  h({ n: 4, tier: 5, path: null }), h({ n: 5, tier: 5, path: null, failures: ['tier3: forbidden_target no'] })]; })()"""
PILL = """(async () => { net.cards[0].screenshots = [{ n: 1, tier: 5, path: null, capture_failed: 'svg_decode_failed' }]; await H.refreshDrawer(true);
  window.pill = q('[data-obs-id=OBS-001] [data-da=shot-tier]'); q('[data-obs-id=OBS-001] [data-da=remove-el]').focus(); return true; })()"""
PILL_SEES = """(() => { const help = q('[data-obs-id=OBS-001] [data-da=shot-help]');
  return [document.activeElement === pill, help.getBoundingClientRect().height > 0, help.textContent === pill.getAttribute('aria-label')]; })()"""


class LinksProbe(FeedbackProbe):
    """Drives the page once and leaves what it saw in `cls.out`."""

    @classmethod
    async def _probe(cls):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/json"))
        cls.cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        await cls._ev("window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await cls._ev(observation_assets.hud_bundle())
        await cls._ev(BOOT)
        out = {"parse": await cls._ev(PARSE), "drawer": await cls._drawer(), "dialog": await cls._dialog()}
        await cls._ev(OPEN)
        out["titles"] = await cls._ev(TITLES)
        out["help"] = await cls._ev(HELP)
        await cls._ev(PILL)
        before = await cls._ev(PILL_SEES)
        await cls._key("Tab", 9)
        out["pill"] = [before, await cls._ev(PILL_SEES)]
        return out

    @classmethod
    async def _key(cls, key, code):
        for kind in ("rawKeyDown", "keyUp"):
            await cls.cdp.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code})

    @classmethod
    async def _type(cls, text, enter=True):
        await cls.cdp.send("Input.insertText", {"text": text})
        if enter:
            await cls._key("Enter", 13)
        await cls._ev("nap()")

    @classmethod
    async def _drawer(cls):
        out, state = {}, "[rels().slice(), says(), field().value]"
        await cls._ev(OPEN)
        await cls._type("obs-002; nope OBS-003")
        out["multi"] = await cls._ev(state + ".concat(document.activeElement === field())")
        await cls._ev("field().value = ''")
        await cls._type("OBS-004", enter=False)
        out["typed"] = await cls._ev("rels().length")
        await cls._ev("field().value = ''")
        await cls._type("OBS-001, OBS-002")
        out["selfAndDuplicate"] = await cls._ev(state + ".concat(net.patches.length)")
        out["chosen"] = await cls._ev(f"(async () => {{ choose(field(), 'OBS-004'); await nap(); return {state}; }})()")
        out["button"] = await cls._ev(f"(async () => {{ field().value = 'OBS-005'; q('[data-obs-id=OBS-001] [data-da=link-rel]').click(); await nap(); return {state}; }})()")
        out["refused"] = await cls._ev(f"(async () => {{ net.refuse = true; field().value = 'OBS-007'; q('[data-da=link-rel]:not([hidden])').click(); await nap(); net.refuse = false; return {state}; }})()")
        out["twice"] = await cls._ev("""(async () => { let go; net.gate = new Promise(r => { go = r; }); const n = net.patches.length, b = q('[data-obs-id=OBS-001] [data-da=link-rel]');
          b.click(); b.click(); const said = says(); go(); net.gate = null; await nap(); return [net.patches.length - n, said]; })()""")
        return out

    @classmethod
    async def _dialog(cls):
        out, state = {}, "[H.pendingRelated.slice(), q('[data-a=status]').textContent, q('[data-a=rel-input]').value]"
        await cls._ev("(async () => { H.toggleDrawer(false); q('[data-a=toggle]').click(); q('[data-a=rel-input]').focus(); await nap(); })()")
        out["options"] = await cls._ev("[...q('[data-a=rel-datalist]').options].map(o => o.value)")
        await cls._type("OBS-001 OBS-002,bad")
        out["multi"] = await cls._ev(state)
        out["blocked"] = await cls._ev(f"(async () => {{ q('[data-a=msg]').value = 'new'; q('[data-a=log]').click(); await nap(); return [net.posts.length].concat({state}); }})()")
        out["chosen"] = await cls._ev(f"(() => {{ choose(q('[data-a=rel-input]'), 'OBS-003'); return {state}; }})()")
        out["button"] = await cls._ev(f"(() => {{ q('[data-a=rel-input]').value = 'OBS-004'; q('[data-a=link-rel]').click(); return {state}; }})()")
        out["logged"] = await cls._ev("""(async () => { q('[data-a=rel-input]').value = 'OBS-005'; q('[data-a=log]').click(); await nap();
          return [net.posts[0].related_ids, H.pendingRelated.length, q('[data-a=rel-input]').value]; })()""")
        out["editing"] = await cls._ev("""(() => { const row = q('[data-a=rel-row]'), was = row.hidden; H.openInComposer({ id: 'OBS-002', message: 'm' });
          const during = row.hidden; H.cancelEdit(); return [was, during, row.hidden]; })()""")
        return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudLinks(LinksProbe, unittest.TestCase):
    def test_parser_takes_every_separator_and_names_what_is_not_an_id(self):
        many, empty, limit, over = self.out["parse"]
        self.assertEqual(many, {"ids": ["OBS-1", "OBS-2", "OBS-3"], "bad": ["foo", "OBS-x"]})
        self.assertEqual(empty, {"ids": [], "bad": []})
        self.assertEqual(limit, observation_fields.MAX_RELATED)
        self.assertEqual(over, ["Over the limit of 30 links: OBS-31, OBS-32"])

    def test_enter_links_valid_ids_and_keeps_the_invalid_one_in_the_field(self):
        self.assertEqual(self.out["drawer"]["multi"], [["OBS-002", "OBS-003"],
                         "Linked OBS-002, OBS-003 to OBS-001. Not a valid ID: nope (use OBS-001)", "nope", True])

    def test_typing_an_id_waits_for_enter_but_choosing_a_suggestion_links(self):
        self.assertEqual(self.out["drawer"]["typed"], 2)
        self.assertEqual(self.out["drawer"]["chosen"], [["OBS-002", "OBS-003", "OBS-004"], "Linked OBS-004 to OBS-001", ""])

    def test_self_links_and_duplicates_are_refused_without_a_request(self):
        rels, says, _, patches = self.out["drawer"]["selfAndDuplicate"]
        self.assertEqual((rels, patches), (["OBS-002", "OBS-003"], 1))
        self.assertEqual(says, "Cannot link observation to itself. OBS-002 is already linked to OBS-001")

    def test_button_still_links_and_a_refused_link_keeps_the_text(self):
        self.assertEqual(self.out["drawer"]["button"][0][-1], "OBS-005")
        self.assertEqual(self.out["drawer"]["refused"][1:], ["Link failed (500): disk full", "OBS-007"])

    def test_a_second_click_while_linking_sends_nothing(self):
        self.assertEqual(self.out["drawer"]["twice"], [1, "Still linking: try again in a moment"])

    def test_dialog_links_the_same_way_and_sends_the_links_with_the_card(self):
        out = self.out["dialog"]
        self.assertEqual(out["options"], ["OBS-005", "OBS-004", "OBS-003", "OBS-002", "OBS-001"])
        self.assertEqual(out["multi"], [["OBS-001", "OBS-002"], "Linked to OBS-001, OBS-002. Not a valid ID: bad (use OBS-001)", "bad"])
        self.assertEqual(out["chosen"][0], ["OBS-001", "OBS-002", "OBS-003"])
        self.assertEqual(out["button"][0][-1], "OBS-004")
        self.assertEqual(out["logged"], [[f"OBS-00{n}" for n in range(1, 6)], 0, ""])

    def test_dialog_does_not_save_over_an_invalid_id(self):
        posts, rels, says, left = self.out["dialog"]["blocked"]
        self.assertEqual((posts, rels, left), (0, ["OBS-001", "OBS-002"], "bad"))
        self.assertIn("Not saved. Not a valid ID: bad", says)

    def test_dialog_field_is_only_for_new_cards(self):
        self.assertEqual(self.out["dialog"]["editing"], [False, True, False])

    def test_every_drawer_button_has_a_title(self):
        self.assertEqual(self.out["titles"]["bare"], [])
        for name in ("close", "confirm", "delete", "delete-confirm", "dismiss", "link-rel", "remove-el", "remove-shot", "remove-trace", "reopen", "undo", "unlink-rel", "up-drop"):
            self.assertIn(name, self.out["titles"]["seen"])

    def test_shot_help_explains_tier_and_failure_in_plain_words(self):
        direct, partial, failed, unknown, private = self.out["help"]
        self.assertEqual(direct, "Shot 1, tier 1: drawn directly from the page. File: a.png")
        self.assertIn("Missing in the picture: an image from another site does not allow copying (tainted img https://x.test/a.png)", partial)
        self.assertNotIn("cross-origin media", partial)
        self.assertEqual(failed, "Shot 3, tier 5: no image was saved, only this note. Reason: the browser could not draw the copied page content (svg_decode_failed)")
        self.assertIn("the reason was not recorded", unknown)
        self.assertIn("private or local address", private)

    def test_tab_reaches_the_pill_and_shows_its_help(self):
        self.assertEqual(self.out["pill"], [[False, False, True], [True, True, True]])


if __name__ == "__main__":
    unittest.main()
