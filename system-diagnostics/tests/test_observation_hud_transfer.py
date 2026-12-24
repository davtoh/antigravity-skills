#!/usr/bin/env python3
"""Chrome-gated OBS-057: Export asks what goes into the file, and Import shows a preview before it saves. Real bundle and real
store routes on a temporary store; the older store is the same one with a `/health` that does not know the choices."""
import json
import unittest

from test_observation_hud_projects import BOOT, FAR, HUD_AT, ProjectsProbe, projects, store  # first: it sets sys.path
import observation_assets
from test_observation_hud_capture import _chrome_available

SETUP = """(() => { window.sent = []; window.saved = []; window.older = false; const send = H.rawFetch;
  H.rawFetch = async (u, o) => { sent.push(o.method + ' ' + u.replace(/^.*\\/api\\/diagnostics/, '')); const r = await send.call(window, u, o);
    if (window.gate && /import/.test(u)) await window.gate;
    if (!older || !/health$/.test(u)) return r; const j = await r.json(); delete j.selective_transfer; return { status: 200, json: async () => j }; };
  const make = URL.createObjectURL; URL.createObjectURL = b => { saved.push(b); return make.call(URL, b); };
  HTMLAnchorElement.prototype.click = function () {};
  window.box = () => q('[data-da=transfer]'); window.t = a => box().querySelector(`[data-da=${a}]`);
  window.labels = a => [...t(a).options].map(o => o.textContent);
  window.ready = () => until(() => t('x-go') && !t('x-go').disabled);
  window.openExport = async () => { q('[data-da=export]').click(); await ready(); };
  window.go = async () => { const n = saved.length; t('x-go').click(); await until(() => saved.length > n && box().hidden); const f = JSON.parse(await saved[n].text());
    return { ids: f.observations.map(o => o.id).sort(), named: f.observations.some(o => 'site' in o || 'project' in o), http: 'http' in f, says: says(), url: sent.filter(s => /export/.test(s)).pop() }; };
  window.pickFile = async f => { const dt = new DataTransfer(), i = q('[data-da=import-file]'); dt.items.add(new File([typeof f === 'string' ? f : JSON.stringify(f)], 'x.json'));
    i.files = dt.files; i.dispatchEvent(new Event('change', { bubbles: true })); };
  window.rows = () => [...box().querySelectorAll('[data-da=i-row]')].map(r => r.textContent.trim());
  window.tick = (name, on) => { const c = [...box().querySelectorAll('[data-da=i-project]')].find(e => e.getAttribute('data-name') === name); if (c.checked !== on) c.click(); };
  return true; })()"""
OPEN = """(async () => { H.toggleDrawer(true); await until(() => /active/.test(says())); const before = box().hidden; await openExport();
  return { before, scope: labels('x-scope'), value: t('x-scope').value, pages: labels('x-page'), names: t('x-names').checked, go: t('x-go').textContent,
    boxes: H.drawerEl.querySelectorAll('[data-da=choose]').length, wide: box().scrollWidth <= box().clientWidth, file: saved.length }; })()"""
PROJECT = "go()"
PAGE_ONLY = """(async () => { await openExport(); t('x-page').focus(); choose('x-page', '/b'); await ready(); const seen = [t('x-go').textContent, document.activeElement === t('x-page')];
  return [seen, await go()]; })()"""
WITH_NAMES = """(async () => { await openExport(); choose('x-page', '/b'); await ready(); choose('x-scope', 'all'); await ready(); const page = t('x-page').value; t('x-names').click();
  return [page, t('x-go').textContent, await go()]; })()"""
CHOSEN = """(async () => { await openExport(); choose('x-scope', 'chosen'); const c = id => q(`[data-obs-id=${id}] [data-da=choose]`), none = [t('x-go').textContent, t('x-go').disabled, !!t('x-page')];
  c('OBS-001').click(); const shut = !q('[data-obs-id] [data-da=msg]'); choose('project', 'Tool'); await until(() => ids().includes('OBS-005')); c('OBS-005').click(); c('OBS-004').click(); c('OBS-004').click();
  choose('project', 'My app'); await until(() => ids().includes('OBS-001')); const kept = c('OBS-001').checked, text = t('x-go').textContent, scope = labels('x-scope').pop();
  const out = await go(); return { none, shut, kept, text, scope, out, left: H.drawerEl.querySelectorAll('[data-da=choose]').length }; })()"""
DELETED = """(async () => { await openExport(); choose('x-scope', 'chosen'); q('[data-obs-id=OBS-001] [data-da=choose]').click(); const n = t('x-go').textContent;
  const real = H.rawFetch; H.rawFetch = async () => ({ status: 200, json: async () => ({ deleted: true }) }); await H.deleteObservation('OBS-001'); H.rawFetch = real; const after = [t('x-go').textContent, t('x-go').disabled]; t('x-cancel').click();
  return [n, after, box().hidden, H.drawerEl.querySelectorAll('[data-da=choose]').length]; })()"""
PREVIEW = """(async () => { await pickFile(%s); await until(() => rows().length); return { rows: rows(), go: t('i-go').textContent, ticked: box().querySelectorAll('[data-da=i-project]:checked').length,
  text: box().textContent, sent: sent.filter(s => /import/.test(s)), bold: !!box().querySelector('b') }; })()"""
CANCEL = "(async () => { t('i-cancel').click(); await nap(); return [box().hidden, sent.filter(s => /import/.test(s)).length]; })()"
APPLY = """(async () => { await pickFile(%s); await until(() => rows().length); ['<b>New</b>', 'My app'].forEach(n => tick(n, false)); const none = t('i-go').disabled; tick('<b>New</b>', true); const some = t('i-go').disabled;
  let open; window.gate = new Promise(r => { open = r; }); t('i-go').click(); t('i-go').click(); await nap(); const busy = [t('i-go').disabled, t('i-cancel').disabled]; open(); window.gate = null;
  await until(() => box().hidden); await nap(200); return { none, some, busy, says: says(), sent: sent.filter(s => /import/.test(s)).slice(-2) }; })()"""
BAD = """(async () => { const out = []; for (const f of ['{bad', { observations: 5 }, { observations: [] }]) { setSays(''); await pickFile(f); await until(() => /failed|no observations/i.test(says())); out.push([says(), box().hidden]); } return out; })()"""
STALE = """(async () => { sent.length = 0; let open; window.gate = new Promise(r => { open = r; }); await pickFile(%s); await until(() => sent.some(s => /dry_run/.test(s))); await openExport(); open(); window.gate = null; await nap(200);
  const kept = !!t('x-go') && !rows().length; t('x-cancel').click(); return kept; })()"""
REFUSED = """(async () => { await openExport(); const real = H.rawFetch; H.rawFetch = async (u, o) => /export/.test(u) ? { status: 400, json: async () => ({ message: 'no such project' }) } : real(u, o);
  t('x-go').click(); await until(() => /failed/.test(says())); const out = [says(), box().hidden, t('x-go').disabled]; H.rawFetch = real; t('x-cancel').click(); return out; })()"""
OLDER_EXPORT = """(async () => { older = true; sent.length = 0; await openExport(); const seen = [labels('x-scope'), !!t('x-page'), !!t('x-names'), box().textContent]; const out = await go(); return [seen, out, sent.slice()]; })()"""
OLDER_IMPORT = """(async () => { sent.length = 0; await pickFile(%s); await until(() => t('i-go')); const seen = [box().textContent, t('i-go').textContent, rows().length, sent.filter(s => /import/.test(s)).length];
  t('i-go').click(); await until(() => box().hidden); await nap(200); return [seen, says(), sent.filter(s => /import/.test(s))]; })()"""


def entry(message, **more):
    return {"kind": "note", "message": message, "page_path": "/x", **more}


class TransferProbe(ProjectsProbe):
    """001-003 are of My app, the page's project (003 is resolved, 002 is on /b); 004-005 are of Tool."""

    @classmethod
    def _fill(cls):
        for text, site, page in (("one", cls.here, "/a"), ("two", cls.here, "/b"), ("three", cls.here, "/a"), ("four", FAR, "/b"), ("five", FAR, "/a")):
            store.add_observation(cls.ws, entry(text, site=site, page_path=page))
        store.patch_observation(cls.ws, "OBS-003", {"status": "resolved"})
        projects.save_rules(cls.ws, {cls.here: "My app", FAR: "Tool"})

    @classmethod
    def _bytes(cls):
        return (cls.ws / ".diagnostics" / "observation_catalog.json").read_bytes()

    @classmethod
    def _messages(cls):
        return sorted(e["message"] for e in store.load_catalog(cls.ws)["observations"])

    @classmethod
    async def _probe(cls, cdp):
        cls.cdp = cdp
        await cdp.send("Page.enable")
        await cdp.send("Page.navigate", {"url": cls.here + "/page"})
        await cls._ev("new Promise(r => { const t = setInterval(() => { if (location.pathname === '/page' && document.body) { clearInterval(t); r(1); } }, 20); })")
        for script in (HUD_AT, observation_assets.hud_bundle(), BOOT, SETUP, "window.setSays = v => { q('[data-a=dstatus]').textContent = v; }; 1"):
            await cls._ev(script)
        out = {}
        for name, script in (("open", OPEN), ("project", PROJECT), ("page", PAGE_ONLY), ("names", WITH_NAMES), ("chosen", CHOSEN), ("deleted", DELETED)):
            out[name] = await cls._ev(script)
        bundle = json.dumps({"observations": [
            entry("one", site=cls.here, page_path="/a"), entry("fresh app", site=cls.here), entry("fresh new", project="<b>New</b>")]})
        before = cls._bytes()
        out["preview"], out["cancel"] = await cls._ev(PREVIEW % bundle), await cls._ev(CANCEL)
        out["untouched"] = cls._bytes() == before
        out["apply"], out["after_apply"] = await cls._ev(APPLY % bundle), cls._messages()
        before = cls._bytes()
        out["bad"], out["stale"], out["refused"] = await cls._ev(BAD), await cls._ev(STALE % bundle), await cls._ev(REFUSED)
        out["older_export"] = await cls._ev(OLDER_EXPORT)
        out["untouched_later"] = cls._bytes() == before
        out["older_import"], out["after_older"] = await cls._ev(OLDER_IMPORT % bundle), cls._messages()
        return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudTransfer(TransferProbe, unittest.TestCase):
    def test_export_opens_a_panel_on_the_drawers_project(self):
        seen = self.out["open"]
        self.assertEqual((seen["before"], seen["value"], seen["go"], seen["file"]), (True, "p:My app", "Export 3", 0))
        self.assertEqual(seen["scope"], ["All observations (5)", "My app (3)", "Tool (2)", "Unsorted (0)", "Chosen cards (0)"])
        self.assertEqual(seen["pages"], ["All pages", "/a", "/b"])
        self.assertEqual((seen["names"], seen["boxes"], seen["wide"]), (False, 0, True))

    def test_exports_a_project_or_a_page_without_names(self):
        whole, (seen, page) = self.out["project"], self.out["page"]
        self.assertEqual((whole["ids"], whole["named"], whole["http"], whole["says"]), (["OBS-001", "OBS-002", "OBS-003"], False, False, "Exported 3 observations"))
        self.assertEqual((seen, page["ids"]), (["Export 1", True], ["OBS-002"]))

    def test_all_with_names_and_a_new_scope_clears_the_page(self):
        page, go, out = self.out["names"]
        self.assertEqual((page, go, len(out["ids"]), out["named"]), ("all", "Export 5", 5, True))

    def test_chosen_cards_stay_chosen_across_filters(self):
        seen = self.out["chosen"]
        self.assertEqual((seen["none"], seen["shut"]), (["Export 0", True, False], True))
        self.assertEqual((seen["kept"], seen["text"], seen["scope"]), (True, "Export 2", "Chosen cards (2)"))
        self.assertEqual((seen["out"]["ids"], seen["left"]), (["OBS-001", "OBS-005"], 0))

    def test_a_deleted_card_is_no_longer_chosen(self):
        self.assertEqual(self.out["deleted"], ["Export 1", ["Export 0", True], True, 0])

    def test_import_shows_counts_per_project_and_saves_nothing(self):
        seen = self.out["preview"]
        self.assertEqual(seen["rows"], ["<b>New</b>: 1 new, 0 updated, 0 skipped", "My app: 1 new, 0 updated, 1 skipped"])
        self.assertEqual((seen["ticked"], seen["bold"], seen["go"]), (2, False, "Import selected"))
        self.assertEqual(seen["sent"], ["POST /observations/import?dry_run=1"])
        self.assertIn("Nothing is saved yet", seen["text"])
        self.assertEqual((self.out["cancel"], self.out["untouched"]), ([True, 1], True))

    def test_only_the_ticked_project_is_imported_once(self):
        seen = self.out["apply"]
        self.assertEqual((seen["none"], seen["some"], seen["busy"]), (True, False, [True, True]))
        self.assertEqual(seen["says"], "Imported 1, updated 0, skipped 0")
        self.assertEqual(seen["sent"], ["POST /observations/import?dry_run=1", "POST /observations/import?project=%3Cb%3ENew%3C%2Fb%3E"])
        self.assertEqual(self.out["after_apply"], sorted(["one", "two", "three", "four", "five", "fresh new"]))

    def test_an_unusable_file_is_named_and_opens_no_panel(self):
        (bad, _), (shape, _), (empty, _) = self.out["bad"]
        self.assertEqual((bad, empty), ("Import failed: invalid JSON", "The file has no observations"))
        self.assertTrue(shape.startswith("Import failed: "), shape)
        self.assertEqual([hidden for _, hidden in self.out["bad"]], [True] * 3)

    def test_a_late_preview_does_not_replace_the_export_panel(self):
        self.assertTrue(self.out["stale"])

    def test_a_refused_export_keeps_the_panel(self):
        self.assertEqual(self.out["refused"], ["Export failed: no such project", False, False])

    def test_an_older_store_exports_all_and_is_sent_no_new_parameter(self):
        (scope, page, names, text), out, sent = self.out["older_export"]
        self.assertEqual((scope, page, names, len(out["ids"])), (["All observations (6)"], False, False, 6))
        self.assertIn("too old", text)
        self.assertFalse([url for url in sent if any(key in url for key in ("project=", "page=", "id=", "site="))], sent)

    def test_an_older_store_warns_before_it_imports_everything(self):
        (text, go, rows, posts), says, sent = self.out["older_import"]
        self.assertIn("no preview", text)
        self.assertEqual((go, rows, posts, self.out["untouched_later"]), ("Import everything", 0, 0, True))
        self.assertEqual((sent, says), (["POST /observations/import"], "Imported 1, updated 0, skipped 2"))
        self.assertIn("fresh app", self.out["after_older"])


if __name__ == "__main__":
    unittest.main()
