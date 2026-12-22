#!/usr/bin/env python3
"""Chrome-gated OBS-049: a click on a shot opens it large, with keys, copy path, copy image and new tab. Real bundle, mouse and keyboard.

The page is served from 127.0.0.1 because clipboard images need a secure page. The clipboard is replaced: a test must not
overwrite the one of the person running it."""
import base64
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from _cdp_page import stop_servers  # noqa: E402
from test_observation_hud_capture import _chrome_available, _solid_png  # noqa: E402
from test_observation_hud_feedback_dom import FeedbackProbe  # noqa: E402

PNG = base64.b64encode(_solid_png()).decode("ascii")
# Shots 1 and 2 are PNG, 3 is a placeholder, 4 is a JPEG by name, 5 is a PNG whose file is gone.
BOOT = """(() => { const H = window.H = window.__FRONTIER_HUD__; window.q = s => H.panelEl.querySelector(s);
  const shot = (n, ext) => ({ n, tier: ext ? 1 : 5, path: ext ? '.diagnostics/screenshots/OBS-001-' + n + '.' + ext : null, failures: [] });
  const net = window.net = { shots: [shot(1, 'png'), shot(2, 'png'), shot(3), shot(4, 'jpg'), shot(5, 'png')], gone: { 5: 1 }, noFile: false, open: false, asked: [], refuse: null };
  const item = () => ({ id: 'OBS-001', kind: 'note', status: 'open', message: 'm', page_path: '/', related_ids: [], screenshots: net.shots.slice(), elements: [] });
  H.rawFetch = async (url, o) => { const reply = (status, body) => ({ status, json: async () => body }), m = /screenshot\\/(\\d+)$/.exec(url), n = m && +m[1];
    if (m && o.method === 'DELETE') { net.shots = net.shots.filter(s => s.n !== n); return reply(200, { deleted: true }); }
    if (/\\/open$/.test(url)) { net.asked.push([o.method, url.replace(/^.*observations/, ''), JSON.parse(o.body)]); return net.refuse ? reply(net.refuse.http, net.refuse) : reply(200, { opened: true }); }
    if (m) return net.gone[n] ? reply(404, { error: 'not_found' }) : reply(200, Object.assign({ id: 'OBS-001', n, type: n === 4 ? 'image/jpeg' : 'image/png', data: PNG },
      { open: net.open }, net.noFile ? {} : { file: '/store/OBS-001-' + n }));
    return reply(200, Object.assign(item(), { observations: [item()], count: 1 })); };
  window.clip = []; window.refuse = false;
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
    writeText: async t => { if (refuse) throw new Error('no'); clip.push(t); },
    write: async items => { if (refuse) throw new DOMException('not allowed', 'NotAllowedError'); const b = await items[0].getType('image/png'); clip.push([b.type, b.size]); } } });
  document.execCommand = () => false;
  window.keys = []; ['keydown', 'keyup'].forEach(t => document.addEventListener(t, e => keys.push(t + ' ' + e.key)));
  window.nap = () => new Promise(r => setTimeout(r, 80));
  window.v = s => q('.fh-view [data-v=' + s + ']');
  window.chip = (n, what) => `[data-obs-id=OBS-001] [data-da=shot-chip][data-n="${n}"] [data-da=${what}]`;
  window.see = () => { const w = q('.fh-view'); if (!w) return null; return { title: v('title').textContent, big: v('img').naturalWidth, inside: w.contains(document.activeElement),
    image: !v('image').hidden, says: v('say').textContent }; };
  return true; })()""".replace("PNG }", json.dumps(PNG) + " }")
OPEN_CARD = "(async () => { H.drawerState.selectedId = 'OBS-001'; H.toggleDrawer(true); await nap(); await nap(); return true; })()"
TOP = """(() => { const r = v('img').getBoundingClientRect(), at = document.elementFromPoint(r.x + 5, r.y + 5);
  return [at === v('img'), q('.fh-view').getAttribute('role'), q('.fh-view').getBoundingClientRect().width === innerWidth]; })()"""


class _Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b"<!doctype html><meta charset=utf-8><button id=host>Host</button>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ViewerProbe(FeedbackProbe):
    """Drives the page once and leaves what it saw in `cls.out`."""

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Page)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(stop_servers, cls.server)
        super().setUpClass()

    @classmethod
    async def _key(cls, key, code, mods=0):
        for kind in ("rawKeyDown", "keyUp"):
            await cls.cdp.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code, "modifiers": mods})
        await cls._ev("nap()")

    @classmethod
    async def _tap(cls, expr, dx=0.5):
        await cls._click(expr, dx)
        await cls._ev("nap()")
        return await cls._ev("see()")

    @classmethod
    async def _probe(cls, cdp):
        cls.cdp = cdp
        await cdp.send("Page.enable")
        await cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{cls.server.server_address[1]}/"})
        await cls._ev("new Promise(r => { const t = setInterval(() => { if (location.port && document.readyState === 'complete') { clearInterval(t); r(true); } }, 20); })")
        await cls._ev("window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await cls._ev(observation_assets.hud_bundle())
        await cls._ev(BOOT)
        await cls._ev(OPEN_CARD)
        return {"open": await cls._open_and_close(), "keys": await cls._keys(), "actions": await cls._actions(),
                "opening": await cls._opening(), "gone": await cls._gone(), "dialog": await cls._dialog()}

    @classmethod
    async def _open_and_close(cls):
        out = {}
        await cls._ev("(() => { const m = q('[data-obs-id=OBS-001] [data-da=msg]'); m.value = 'typing'; m.dispatchEvent(new Event('input', { bubbles: true })); return true; })()")
        out["thumb"] = await cls._tap("q(chip(1, 'shot-thumb'))")
        out["top"] = await cls._ev(TOP)
        out["bar"] = await cls._tap("v('title')")
        out["x"] = await cls._tap("v('close')")
        out["focus"] = await cls._ev(f"document.activeElement === q(chip(1, 'shot-open'))")
        out["label"] = await cls._tap("q(chip(2, 'shot-open'))")
        out["outside"] = await cls._tap("v('stage')", 0.02)
        out["placeholder"] = await cls._tap("q('[data-obs-id=OBS-001] [data-da=shot-chip][data-n=\"3\"] .fh-chip-label')")
        out["tier"] = await cls._tap("q(chip(1, 'shot-tier'))")
        out["remove"] = await cls._tap("q(chip(1, 'remove-shot'))")
        out["marked"] = await cls._ev("H.removedShots('OBS-001')")
        out["undo"] = await cls._tap("q(chip(1, 'undo-shot'))")
        out["typed"] = await cls._ev("q('[data-obs-id=OBS-001] [data-da=msg]').value")
        return out

    @classmethod
    async def _keys(cls):
        out, title = {}, "see() && see().title"
        await cls._ev("H.pick(); q(chip(1, 'shot-open')).focus(); keys.length = 0; true")
        await cls._key("Enter", 13)
        await cls._ev("keys.length = 0; true")
        walk = [await cls._ev(title)]
        for key, code in (("ArrowLeft", 37), ("ArrowRight", 39), ("ArrowRight", 39), ("ArrowLeft", 37)):
            await cls._key(key, code)
            walk.append(await cls._ev(title))
        out["walk"] = walk
        inside = []
        for _ in range(9):
            await cls._key("Tab", 9)
            inside.append(await cls._ev("see().inside"))
        await cls._key("Tab", 9, 8)
        out["trap"] = inside + [await cls._ev("see().inside")]
        await cls._key("Escape", 27)
        out["escape"] = await cls._ev("[see(), H.isPicking(), keys.slice(), document.activeElement === q(chip(1, 'shot-open'))]")
        await cls._key("Escape", 27)
        out["second"] = await cls._ev("[H.isPicking(), keys.slice()]")
        return out

    @classmethod
    async def _actions(cls):
        out = {}
        await cls._tap("q(chip(1, 'shot-open'))")
        out["path"] = (await cls._tap("v('path')"))["says"]
        out["image"] = (await cls._tap("v('image')"))["says"]
        out["clip"] = await cls._ev("clip.splice(0)")
        await cls._ev("refuse = true")
        out["refused"] = [(await cls._tap(f"v('{a}')"))["says"] for a in ("path", "image")]
        await cls._ev("refuse = false")
        before = {t["targetId"] for t in (await cls.cdp.send("Target.getTargets"))["targetInfos"]}
        out["tab"] = (await cls._tap("v('tab')"))["says"]
        # Only pages: Chrome may start one of its own extensions (a `chrome-extension` target) at any moment.
        new = [t for t in (await cls.cdp.send("Target.getTargets"))["targetInfos"] if t["targetId"] not in before and t["type"] == "page"]
        out["tabs"] = [t["url"].split(":")[0] for t in new]
        for t in new:
            await cls.cdp.send("Target.closeTarget", {"targetId": t["targetId"]})
        out["blocked"] = await cls._ev("(async () => { const o = window.open; window.open = () => null; v('tab').click(); window.open = o; return see().says; })()")
        await cls._key("Escape", 27)
        out["jpeg"] = await cls._tap("q(chip(4, 'shot-open'))")
        await cls._key("Escape", 27)
        out["insecure"] = await cls._ev("""(async () => { const c = window.ClipboardItem; window.ClipboardItem = undefined; q(chip(1, 'shot-open')).click(); await nap();
          const s = see().image; window.ClipboardItem = c; v('close').click(); return s; })()""")
        await cls._ev("net.noFile = true")
        await cls._tap("q(chip(1, 'shot-open'))")
        out["oldStore"] = (await cls._tap("v('path')"))["says"]
        await cls._key("Escape", 27)
        return out

    @classmethod
    async def _opening(cls):
        shown = "['folder', 'app'].map(n => !v(n).hidden)"
        await cls._tap("q(chip(1, 'shot-open'))")
        out = {"off": await cls._ev(shown)}
        await cls._key("Escape", 27)
        await cls._ev("net.open = true")
        await cls._tap("q(chip(1, 'shot-open'))")
        out["on"] = await cls._ev(shown)
        out["says"] = [(await cls._tap(f"v('{a}')"))["says"] for a in ("folder", "app")]
        out["asked"] = await cls._ev("net.asked.splice(0)")
        await cls._ev("net.refuse = { http: 500, error: 'open_failed', message: 'no program' }")
        out["failed"] = (await cls._tap("v('app')"))["says"]
        await cls._ev("net.refuse = null; net.open = false")
        await cls._key("Escape", 27)
        return out

    @classmethod
    async def _gone(cls):
        out = {"missing": await cls._tap("q(chip(5, 'shot-open'))"), "says": await cls._ev("q('[data-a=dstatus]').textContent")}
        await cls._tap("q(chip(2, 'shot-open'))")
        await cls._ev("H.deleteShot('OBS-001', 1)")
        out["other"] = await cls._ev("see().title")
        await cls._ev("H.deleteShot('OBS-001', 2)")
        out["deleted"] = await cls._ev("see()")
        await cls._ev("window.keys.length = 0; document.getElementById('host').focus(); true")
        await cls._key("ArrowLeft", 37)
        out["released"] = await cls._ev("keys.slice()")
        return out

    @classmethod
    async def _dialog(cls):
        await cls._ev("(async () => { H.openInComposer(await H.getObservation('OBS-001')); await nap(); q('[data-a=msg]').value = 'half a sentence'; return true; })()")
        out = {"open": await cls._tap("q('[data-a=saved-shots] [data-da=shot-open]')")}
        await cls._key("Escape", 27)
        out["after"] = await cls._ev("[see(), H.editingId, q('[data-a=msg]').value, document.activeElement === q('[data-a=saved-shots] [data-da=shot-open]')]")
        return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudShotViewer(ViewerProbe, unittest.TestCase):
    def test_preview_and_label_open_the_picture_on_top(self):
        out = self.out["open"]
        self.assertEqual(out["thumb"], {"title": "Shot 1 of OBS-001 (1 of 4)", "big": 200, "inside": True, "image": True, "says": ""})
        self.assertEqual(out["top"], [True, "dialog", True])
        self.assertEqual(out["label"]["title"], "Shot 2 of OBS-001 (2 of 4)")

    def test_x_and_a_click_outside_close_it_but_the_bar_does_not(self):
        out = self.out["open"]
        self.assertEqual((out["bar"]["title"], out["x"], out["outside"]), ("Shot 1 of OBS-001 (1 of 4)", None, None))
        self.assertTrue(out["focus"], "focus must return to the pill")

    def test_other_controls_of_the_pill_keep_their_own_click(self):
        out = self.out["open"]
        self.assertEqual([out[k] for k in ("placeholder", "tier", "remove", "undo")], [None] * 4)
        self.assertEqual((out["marked"], out["typed"]), ([1], "typing"))

    def test_arrows_skip_shots_without_a_picture_and_stop_at_the_ends(self):
        self.assertEqual([t.split(" of ")[0] for t in self.out["keys"]["walk"]], ["Shot 1", "Shot 1", "Shot 2", "Shot 4", "Shot 2"])

    def test_tab_stays_inside(self):
        self.assertEqual(self.out["keys"]["trap"], [True] * 10)

    def test_escape_closes_only_the_viewer(self):
        self.assertEqual(self.out["keys"]["escape"], [None, True, [], True], "Pick stays on, the page sees no key, focus returns")
        self.assertFalse(self.out["keys"]["second"][0], "the next Escape is Pick's again")

    def test_copy_path_and_copy_image(self):
        out = self.out["actions"]
        self.assertEqual((out["path"], out["image"]), ("Copied /store/OBS-001-1", "Copied the image"))
        self.assertEqual(out["clip"], ["/store/OBS-001-1", ["image/png", len(base64.b64decode(PNG))]])

    def test_refused_copy_says_why(self):
        path, image = self.out["actions"]["refused"]
        self.assertEqual(path, "Copy failed, select it here: /store/OBS-001-1")
        self.assertIn("Copy failed: not allowed", image)
        self.assertIn("did not send the file path", self.out["actions"]["oldStore"])

    def test_new_tab_uses_a_blob_address_and_says_when_blocked(self):
        out = self.out["actions"]
        self.assertEqual((out["tab"], out["tabs"]), ("Opened in a new tab", ["blob"]))
        self.assertIn("blocked the new tab", out["blocked"])

    def test_copy_image_is_hidden_when_it_cannot_work(self):
        self.assertEqual((self.out["actions"]["jpeg"]["image"], self.out["actions"]["insecure"]), (False, False))

    def test_open_buttons_show_only_when_the_store_allows_it(self):
        out = self.out["opening"]
        self.assertEqual((out["off"], out["on"]), ([False, False], [True, True]))

    def test_open_buttons_send_only_the_shot_and_where(self):
        out = self.out["opening"]
        self.assertEqual(out["asked"], [["POST", "/OBS-001/screenshot/1/open", {"in": where}] for where in ("folder", "app")])
        self.assertEqual(out["says"], ["Shown in its folder", "Opened in the default app"])
        self.assertEqual(out["failed"], "Opening failed (500): no program")

    def test_deleted_or_missing_shot_closes_it_and_gives_the_keys_back(self):
        out = self.out["gone"]
        self.assertEqual((out["missing"], out["deleted"]), (None, None))
        self.assertIn("Shot 5 of OBS-001", out["says"])
        self.assertEqual(out["other"], "Shot 2 of OBS-001 (1 of 3)")
        self.assertEqual(out["released"], ["keydown ArrowLeft", "keyup ArrowLeft"])

    def test_edit_dialog_opens_it_and_keeps_the_text(self):
        out = self.out["dialog"]
        self.assertEqual(out["open"]["title"], "Shot 4 of OBS-001 (1 of 2)")
        self.assertEqual(out["after"], [None, "OBS-001", "half a sentence", True])


if __name__ == "__main__":
    unittest.main()
