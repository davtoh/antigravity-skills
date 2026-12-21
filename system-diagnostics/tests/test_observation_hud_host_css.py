#!/usr/bin/env python3
"""Chrome-gated OBS-001/OBS-002 check: host form CSS (Foundation 5 rules) must not restyle HUD controls.

Every visible control in the dialog and the drawer keeps readable text at rest, on hover and on focus, and every select
paints its arrow. Hover and focus are forced over CDP, the arrow is checked in a screenshot. Skips without Chrome."""
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from cdp_chrome import find_chrome_executable  # noqa: E402
from _cdp_page import run_on_page  # noqa: E402
from test_observation_hud_capture import _chrome_available, decode_gray, wait_debug_port  # noqa: E402

# Foundation 5 form rules, without its background SVG arrow (the host's, not the HUD's) and its transitions (they hide the
# hover colors from a computed style read right after the state is forced).
HOST_CSS = """
button,.button{background-color:#008cba;border:0 solid #007095;color:#fff;font-size:1rem;line-height:normal;margin:0 0 1.25rem;
  padding:1rem 2rem 1.0625rem;display:inline-block}
button:hover,button:focus{background-color:#fafafa;color:#fff}
select{-webkit-appearance:none !important;appearance:none !important;background-color:#fafafa;border-radius:0;border:1px solid #ccc;
  color:rgba(0,0,0,.75);font-size:.875rem;height:2.3125rem;padding:.5rem}
select:hover{background-color:#f3f3f3;border-color:#999}
input[type="text"],input[type="search"],textarea{appearance:none;background-color:#fff;border:1px solid #ccc;color:rgba(0,0,0,.75);
  height:2.3125rem;margin:0 0 1rem;width:100%}
input[type="text"]:focus,input[type="search"]:focus,textarea:focus{background:#fafafa;border-color:#999;outline:none}
label{color:#262626;font-weight:700}
input[type=checkbox]{display:inline-block;width:1rem;height:1rem;margin:0 0 1rem;opacity:0}
input[type=checkbox]+label::before{content:"";position:absolute;width:1rem;height:1rem;border:1px solid #999}
"""
RECORD_MENU = """(() => { const p = window.__FRONTIER_HUD__.panelEl; window.__FRONTIER_HUD__.toggleDrawer(false); p.querySelector('[data-a=card]').hidden = false;
  p.querySelector('[data-rec-menu]').open = true;
  return [...p.querySelectorAll('input[data-rt]')].map(b => { const s = getComputedStyle(b), r = b.getBoundingClientRect();
    return { key: b.dataset.rt, opacity: s.opacity, appearance: s.appearance, w: r.width, h: r.height, disabled: b.disabled, checked: b.checked,
      hit: document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === b, x: r.x, y: r.y }; }); })()"""
SETUP = """(async () => { const H = window.__FRONTIER_HUD__;
  const item = { id: 'OBS-001', kind: 'note', status: 'open', message: 'hello', page_path: '/', elements: [], created_at: '2026-01-01T00:00:00Z' };
  H.rawFetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve({ observations: [item] }) });
  if (ROOTSEL === '.fh-card') { H.panelEl.querySelector('[data-a=card]').hidden = false; return true; }
  H.toggleDrawer(true);
  for (let i = 0; i < 100; i++) {
    const head = H.panelEl.querySelector('.fh-item-head');
    if (head && H.panelEl.querySelector('.fh-item textarea')) return true;
    if (head && i % 10 === 0) head.click();
    await new Promise(r => setTimeout(r, 50));
  }
  return false; })()"""
CONTRAST = """function () { const s = getComputedStyle(this), rgb = c => c.match(/[\\d.]+/g).map(Number);
  const lum = c => c.slice(0, 3).map(v => (v /= 255) <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4)).reduce((t, v, i) => t + v * [.2126, .7152, .0722][i], 0);
  const f = rgb(s.color), b = rgb(s.backgroundColor), x = lum(f), y = lum(b);
  return { name: this.tagName + ' ' + (this.dataset.a || this.dataset.da || this.className), shown: this.getClientRects().length > 0, hiddenAttr: this.hidden,
    opaque: b.length < 4 || b[3] === 1, ratio: (Math.max(x, y) + .05) / (Math.min(x, y) + .05), color: s.color, bg: s.backgroundColor }; }"""
ARROW_CLIP = """function () { this.scrollIntoView({ block: 'nearest' }); const r = this.getBoundingClientRect();
  return { x: r.right - 22, y: r.top + 3, width: 19, height: r.height - 6, scale: 1 }; }"""
STATES = {"rest": [], "hover": ["hover"], "focus": ["focus", "focus-visible"]}


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudHostCss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--window-size=1200,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)
        try:
            cls.out = {sel: run_on_page(cls.port, cls._probe, sel) for sel in (".fh-card", ".fh-drawer")}
        except BaseException:  # tearDownClass does not run when setUpClass fails, so stop Chrome here
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        shutil.rmtree(cls.profile, ignore_errors=True)

    @classmethod
    async def _probe(cls, cdp, root_sel):
        page = f"<!doctype html><html><head><style>{HOST_CSS}</style></head><body><p>host</p></body></html>"
        for domain in ("Page", "DOM", "CSS"):
            await cdp.send(f"{domain}.enable")
        boot = (f"document.open();document.write({json.dumps(page)});document.close();delete window.__FRONTIER_HUD__;"
                "window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation';")
        for expr in (boot, observation_assets.hud_bundle(), SETUP.replace("ROOTSEL", json.dumps(root_sel))):
            res = await cdp.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        ready = res["result"].get("value")
        doc = await cdp.send("DOM.getDocument")
        query = {"nodeId": doc["root"]["nodeId"], "selector": ",".join(f"{root_sel} {t}" for t in ("button", "select", "input", "textarea", "summary"))}
        rows, arrows = [], {}
        for node in (await cdp.send("DOM.querySelectorAll", query))["nodeIds"]:
            for state, pseudo in STATES.items():
                await cdp.send("CSS.forcePseudoState", {"nodeId": node, "forcedPseudoClasses": pseudo})
                rows.append({**await cls._call(cdp, node, CONTRAST), "state": state})
            await cdp.send("CSS.forcePseudoState", {"nodeId": node, "forcedPseudoClasses": []})
            if rows[-1]["shown"] and rows[-1]["name"].startswith("SELECT"):
                arrows[rows[-1]["name"]] = await cls._arrow_pixels(cdp, node)
        return {"ready": ready, "rows": rows, "arrows": arrows}

    @staticmethod
    async def _call(cdp, node, fn):
        obj = (await cdp.send("DOM.resolveNode", {"nodeId": node}))["object"]["objectId"]
        return (await cdp.send("Runtime.callFunctionOn", {"objectId": obj, "functionDeclaration": fn, "returnByValue": True}))["result"]["value"]

    @classmethod
    async def _arrow_pixels(cls, cdp, node):
        """Pixels in the select's right end that clearly differ from its background (the top-left pixel of the strip)."""
        shot = await cdp.send("Page.captureScreenshot", {"format": "png", "clip": await cls._call(cdp, node, ARROW_CLIP)})
        rows = decode_gray(base64.b64decode(shot["data"]))[2]
        return sum(abs(v - rows[0][0]) > 60 for row in rows for v in row)

    def test_controls_stay_readable_at_rest_hover_and_focus(self):
        for sel, out in self.out.items():
            shown = [r for r in out["rows"] if r["shown"]]
            self.assertTrue(out["ready"] and len(shown) >= 12, (sel, out["ready"], len(shown)))
            bad = [r for r in shown if not r["opaque"] or r["ratio"] < 4.5]
            self.assertEqual(bad, [], sel)

    def test_every_select_paints_an_arrow(self):
        for sel, count in ((".fh-card", 1), (".fh-drawer", 3)):
            arrows = self.out[sel]["arrows"]
            self.assertEqual(len(arrows), count, (sel, arrows))
            self.assertTrue(all(n >= 5 for n in arrows.values()), (sel, arrows))

    @staticmethod
    async def _record_menu(cdp):
        """The Record menu's boxes under the host CSS, how many pixels each paints, and the boxes again after a real click on the first."""
        async def boxes():
            return (await cdp.send("Runtime.evaluate", {"expression": RECORD_MENU, "returnByValue": True}))["result"]["value"]
        before, painted = await boxes(), []
        for b in before:
            clip = {"x": b["x"] - 2, "y": b["y"] - 2, "width": b["w"] + 4, "height": b["h"] + 4, "scale": 1}
            rows = decode_gray(base64.b64decode((await cdp.send("Page.captureScreenshot", {"format": "png", "clip": clip}))["data"]))[2]
            painted.append(sum(abs(v - rows[0][0]) > 40 for row in rows for v in row))
        for kind in ("mousePressed", "mouseReleased"):
            await cdp.send("Input.dispatchMouseEvent", {"type": kind, "x": before[0]["x"] + 6, "y": before[0]["y"] + 6, "button": "left", "clickCount": 1})
        return before, painted, await boxes()

    def test_record_options_show_and_toggle_on_a_host_that_hides_checkboxes(self):
        before, painted, after = run_on_page(self.port, self._record_menu)
        self.assertEqual(len(before), 6)
        for box, pixels in zip(before, painted):
            self.assertEqual((box["opacity"], box["appearance"], box["w"], box["h"], box["hit"]), ("1", "auto", 13, 13, True), box)
            self.assertGreaterEqual(pixels, 20, box["key"])
        self.assertNotEqual(before[0]["checked"], after[0]["checked"])

    def test_hidden_controls_stay_hidden(self):
        leaked = [r["name"] for out in self.out.values() for r in out["rows"] if r["hiddenAttr"] and r["shown"]]
        self.assertEqual(leaked, [])


if __name__ == "__main__":
    unittest.main()
